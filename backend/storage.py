"""Local catalog. Perceptual data is keyed by exact file hash, never a person id."""
from contextlib import contextmanager
from datetime import datetime
from hashlib import sha256
from pathlib import Path
import json
import os
import sqlite3
import threading
from uuid import uuid4

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from .query import metadata

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "demo_images"
_LOCAL = Path(os.environ.get("LOCALAPPDATA") or Path.home())
DATA = Path(os.environ.get("SHIXUN_DATA") or _LOCAL / "Shixun09" / "competition").resolve()
EXPORTS = DATA / "exports"
ASSETS = DATA / "assets"
STAGING = DATA / "staging"
DB = DATA / "catalog.sqlite3"
LOCK = threading.RLock()
EXTS = {".jpg", ".jpeg", ".webp", ".bmp", ".png", ".avif", ".gif", ".tif", ".tiff"}
MAX_FILE = 25 * 1024**2
MAX_PIXELS = 36_000_000

SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS batches (
 id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, created_at TEXT NOT NULL,
 is_demo INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS assets (
 digest TEXT PRIMARY KEY, width INTEGER NOT NULL, height INTEGER NOT NULL,
 version TEXT NOT NULL, features BLOB NOT NULL, boxes TEXT NOT NULL, ext TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS images (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 batch_id INTEGER NOT NULL REFERENCES batches(id) ON DELETE CASCADE,
 digest TEXT NOT NULL REFERENCES assets(digest),
 file_key TEXT NOT NULL, captured_at TEXT NOT NULL, camera_id TEXT NOT NULL,
 camera_name TEXT NOT NULL, metadata_source TEXT NOT NULL, reviewed INTEGER NOT NULL DEFAULT 0,
 UNIQUE(batch_id,digest), UNIQUE(batch_id,file_key));
CREATE INDEX IF NOT EXISTS ix_filter ON images(batch_id,camera_id,captured_at);
CREATE INDEX IF NOT EXISTS ix_hash ON images(digest);
CREATE TABLE IF NOT EXISTS exports (
 id INTEGER PRIMARY KEY AUTOINCREMENT, filename TEXT UNIQUE NOT NULL, count INTEGER NOT NULL,
 created_at TEXT NOT NULL, size INTEGER NOT NULL);
"""

def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

@contextmanager
def db():
    con = sqlite3.connect(DB, timeout=15)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    try:
        with con:
            yield con
    finally:
        con.close()

def init():
    for d in (ASSETS, EXPORTS, STAGING):
        d.mkdir(parents=True, exist_ok=True)
    with db() as c:
        c.executescript(SCHEMA)
        remove_unused(c)

def setting(c, key):
    row = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row[0] if row else None

def update(c, key, value):
    c.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (key,str(value)))

def check_batch(c, bid):
    row = c.execute("SELECT * FROM batches WHERE id=?", (bid,)).fetchone()
    if not row:
        raise ValueError("未找到这个批次，请刷新后重试")
    return row

def info(c):
    batches = []
    for b in c.execute("""SELECT b.*, count(i.id) AS count,
            count(CASE WHEN i.captured_at='' THEN 1 END) AS missing_time,
            count(CASE WHEN i.camera_id='' THEN 1 END) AS missing_camera FROM batches b
            LEFT JOIN images i ON i.batch_id=b.id GROUP BY b.id ORDER BY b.id DESC"""):
        cams = [dict(row) for row in c.execute("""SELECT camera_id AS id, max(camera_name) AS name
            FROM images WHERE batch_id=? AND camera_id<>'' GROUP BY camera_id ORDER BY camera_id""", (b["id"],))]
        batches.append(dict(b, is_demo=bool(b["is_demo"]), cameras=cams))
    active = int(setting(c, "active") or 0)
    if not any(b["id"] == active for b in batches):
        active = batches[0]["id"] if batches else None
    return {"batches":batches, "active_id":active, "total":sum(b["count"] for b in batches)}

def asset_path(row, thumb=False):
    return ASSETS / (row["digest"] + (".thumb.jpg" if thumb else row["ext"]))

def remove_unused(c):
    unused = list(c.execute("SELECT digest,ext FROM assets a WHERE NOT EXISTS (SELECT 1 FROM images i WHERE i.digest=a.digest)"))
    for row in unused:
        for thumb in (False,True):
            try:
                asset_path(row,thumb).unlink(missing_ok=True)
            except PermissionError:
                break
        else:
            c.execute("DELETE FROM assets WHERE digest=?", (row["digest"],))

def _rgb(src):
    im = ImageOps.exif_transpose(src)
    if "A" in im.getbands() or "transparency" in im.info:
        rgba = im.convert("RGBA")
        im = Image.new("RGB",rgba.size,"white")
        im.paste(rgba,mask=rgba.getchannel("A"))
    else:
        im = im.convert("RGB")
    im.info.clear()
    return im

def _save(im, path):
    tmp = path.with_name(uuid4().hex + path.suffix)
    try:
        if path.suffix == ".png":
            im.save(tmp,compress_level=3)
        else:
            im.save(tmp,quality=90,subsampling=0)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)

def _decode(path):
    try:
        with Image.open(path,formats=["JPEG","PNG","WEBP","BMP","AVIF","GIF","TIFF"]) as src:
            if (getattr(src,"is_animated",False) or getattr(src,"n_frames",1)!=1
                    or src.width*src.height>MAX_PIXELS or min(src.size)<12):
                raise ValueError("仅支持 12 像素以上、3600 万像素以内的静态图片")
            try:
                exif = str(src.getexif().get_ifd(34665).get(36867) or src.getexif().get(36867) or "")
            except (KeyError,TypeError,ValueError,SyntaxError,OSError):
                exif = ""
            return _rgb(src), exif
    except (UnidentifiedImageError,Image.DecompressionBombError,OSError,SyntaxError,EOFError,OverflowError) as exc:
        raise ValueError("图片损坏或格式不支持") from exc

def _encoded(im, path, digest, engine):
    # Precompute ONLY the immutable, bundled example pictures. On replacement,
    # model change or cache damage, transparently use the regular encoder.
    cache = DEMO / (engine.VERSION + ".npz")
    if path.parent == DEMO and cache.is_file():
        try:
            with np.load(cache, allow_pickle=False) as f:
                matrix = f[digest]
                rects = f[digest + "_boxes"]
                if (matrix.shape == (len(rects)+1, engine.DIM) and rects.shape[1:] == (4,)
                        and np.isfinite(matrix).all() and np.all((0 <= rects) & (rects <= 1))):
                    return matrix, [None] + rects.tolist()
        except (ValueError, KeyError, OSError, EOFError, IndexError):
            pass
    return engine.encode_image(im)

def prepare(filename, path, row, defaults, engine):
    if Path(filename).suffix.lower() not in EXTS or not 0 < path.stat().st_size <= MAX_FILE:
        raise ValueError("仅支持 25 MB 以内的静态 JPG、PNG、WebP、BMP、AVIF、GIF、TIFF 图片")
    digest = sha256(path.read_bytes()).hexdigest()
    key = sha256(filename.casefold().encode("utf-8")).hexdigest()
    im,exif = _decode(path)
    meta = metadata(filename,exif,row,defaults)
    meta["camera_id"] = meta["camera_id"] or meta["camera_name"]
    if any(len(s)>100 or "\0" in s for s in meta.values()):
        raise ValueError("元数据字段无效或过长")
    with db() as c:
        a = c.execute("SELECT digest,version,ext FROM assets WHERE digest=?", (digest,)).fetchone()
    if not (a and a["version"]==engine.VERSION and all(asset_path(a,t).is_file() for t in (True,False))):
        matrix,boxes = _encoded(im,path,digest,engine)
        assert len(matrix)==len(boxes)>0 and np.isfinite(matrix).all()
        features = np.ascontiguousarray(matrix,dtype="<f4").tobytes()
        # Lossless full-resolution RGB copy; no original filename, EXIF, GPS or author tags.
        full = ASSETS / (digest+".png")
        thumb = ASSETS / (digest+".thumb.jpg")
        _save(im,full)
        thumbnail = im.copy()
        thumbnail.thumbnail((780,560),Image.Resampling.LANCZOS)
        _save(thumbnail,thumb)
        with db() as c:
            c.execute("""INSERT INTO assets VALUES (?,?,?,?,?,?,?)
            ON CONFLICT(digest) DO UPDATE SET version=excluded.version,features=excluded.features,
                boxes=excluded.boxes,ext=excluded.ext""",
                (digest,im.width,im.height,engine.VERSION,features,json.dumps(boxes),".png"))
    return dict(meta,digest=digest,file_key=key)

def commit_batch(prepared,name,bid,demo):
    with LOCK,db() as c:
        if demo:
            old = c.execute("SELECT id FROM batches WHERE is_demo=1").fetchone()
            if old:
                c.execute("DELETE FROM batches WHERE id=?",(old[0],))
        if bid is None:
            bid = c.execute("INSERT INTO batches(name,created_at,is_demo) VALUES(?,?,?)",
                (name or now()+" 导入",now(),int(demo))).lastrowid
        else:
            check_batch(c,bid)
            # A mixed batch must never be replaced by restoring the built-in demo.
            c.execute("UPDATE batches SET is_demo=0 WHERE id=?",(bid,))
        for p in prepared:
            c.execute("DELETE FROM images WHERE batch_id=? AND file_key=? AND digest<>?",
                     (bid,p["file_key"],p["digest"]))
            c.execute("""INSERT INTO images(batch_id,digest,file_key,captured_at,camera_id,camera_name,metadata_source)
                 VALUES(:batch_id,:digest,:file_key,:captured_at,:camera_id,:camera_name,:metadata_source)
                 ON CONFLICT(batch_id,digest) DO UPDATE SET file_key=excluded.file_key,
                 captured_at=excluded.captured_at,camera_id=excluded.camera_id,
                 camera_name=excluded.camera_name,metadata_source=excluded.metadata_source""",dict(p,batch_id=bid))
        update(c,"active",bid)
        update(c,"initialized",1)
        return bid
