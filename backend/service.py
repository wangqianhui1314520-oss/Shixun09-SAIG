"""SQL metadata filtering precedes cosine scoring. An image occupies at most one result slot."""
from datetime import datetime
from time import perf_counter
import io
import csv
import json
import zipfile
import shutil
from uuid import uuid4
from typing import Literal
import numpy as np
from pydantic import BaseModel, Field
from . import storage as s, engine, vision_review
from .query import parse_query

class Search(BaseModel):
    batch_id: int
    deep_review: bool=False
    broad: bool=False
    query: str=Field(default="", max_length=300)
    camera_id: str=Field(default="", max_length=100)
    date: str=""
    start: str=""
    end: str=""
    page: int=Field(default=1,ge=1,le=10000000)
    size: int=Field(default=24,ge=1,le=100)

def clock(value):
    if value in ("24:00","24:00:00"):
        return "24:00:00"
    for fmt in ("%H:%M:%S","%H:%M"):
        try:
            return datetime.strptime(value,fmt).strftime("%H:%M:%S")
        except ValueError:
            pass
    raise ValueError("时间格式需要为 HH:MM 或 HH:MM:SS")

def where(c, req):
    s.check_batch(c,req.batch_id)
    cams=dict(c.execute("""SELECT camera_id,max(camera_name) FROM images
             WHERE batch_id=? GROUP BY camera_id""",(req.batch_id,)).fetchall())
    filters=parse_query(req.query,cams)
    if req.date:
        try:
            filters["date"]=datetime.strptime(req.date,"%Y-%m-%d").strftime("%Y-%m-%d")
        except ValueError:
            raise ValueError("日期格式需要为 YYYY-MM-DD")
    if req.camera_id:
        filters["camera_id"]=req.camera_id
    if req.start:
        filters.update(start=clock(req.start),exclusive=False)
    if req.end:
        filters["end"]=clock(req.end)
    clauses=["i.batch_id=?"]
    params=[req.batch_id]
    if filters["camera_id"]:
        clauses.append("i.camera_id=?")
        params.append(filters["camera_id"])
    day=filters["date"]
    if day:
        clauses.append("substr(i.captured_at,1,10)=?" if len(day)==10 else "substr(i.captured_at,6,5)=?")
        params.append(day)
    start,end=filters["start"],filters["end"]
    if start or end:
        clauses.append("i.captured_at<>''")
        if start and end and start>=end:
            raise ValueError("结束时间需晚于开始时间，请按单日时间段筛选")
        if start:
            clauses.append("substr(i.captured_at,12,8)" + (">?" if filters["exclusive"] else ">=?"))
            params.append(start)
        if end:
            clauses.append("substr(i.captured_at,12,8)<?")
            params.append(end)
    return " AND ".join(clauses),params,filters

def search(req: Search, config_path=s.ROOT/"settings.json"):
    tic=perf_counter()
    first=(req.page-1)*req.size
    with s.db() as c:
        c.execute("BEGIN")
        expr,args,filters=where(c,req)
        total=c.execute("SELECT count(*) FROM images i WHERE "+expr,args).fetchone()[0]
        q=filters["visual"]
        tail=(" ,a.features,a.boxes,a.version,a.digest,a.ext" if q else "")
        sql="""SELECT i.id,i.captured_at,i.camera_id,i.camera_name,i.reviewed,a.width,a.height""" +tail+"""
               FROM images i JOIN assets a ON i.digest=a.digest WHERE """+expr+""" ORDER BY i.captured_at DESC,i.id DESC"""
        if not q:
            sql+=" LIMIT ? OFFSET ?"
            args.extend([req.size,first])
        rows=list(c.execute(sql,args))
    pool_total=strict_total=total
    targets=[]
    suggestions=[]
    review={}
    enhancement=None
    note=engine.review_note(q)
    if rows and q:
        settings=json.loads(config_path.read_text(encoding="utf-8-sig"))
        use_regions=settings["use_regions"]
        offsets=[0]
        mats=[]
        boxes=[]
        paths=[]
        for r in rows:
            if r["version"]!=engine.VERSION:
                raise ValueError("此批次的模型版本过旧，请重新导入图片")
            a=np.frombuffer(r["features"],dtype="<f4").reshape(-1,engine.DIM)
            if not use_regions:
                a=a[:1]
            mats.append(a)
            boxes.append(json.loads(r["boxes"]) if use_regions else [None])
            paths.append(s.asset_path(r, True))
            offsets.append(offsets[-1]+len(a))
        ranked=engine.rank(q,np.concatenate(mats),offsets,boxes,paths,
                           hybrid=settings.get("retrieval")=="hybrid")
        if req.deep_review and settings.get("vision_review",False):
            ranked,explained,enhancement=vision_review.refine(q,ranked,paths,tic,req.deep_review)
            review={rows[i]["id"]:reason for i,reason in explained.items()}
            if engine.negative_query(q) and enhancement["state"]=="used":
                note="已按画面复核主体，排除条件仍需人工确认。"
        elif settings.get("vision_review",False):
            enhancement=vision_review.status("skipped","快速检索 · 可按需深度复核。")
        else:
            enhancement=vision_review.status("off","仅使用基础检索。")
        priority=sorted((i for i,r in enumerate(ranked) if r[2]),
                        key=lambda i:-ranked[i][0])[:5]
        strict_total=len(priority)
        if not req.broad and first==0 and not strict_total:
            # Reuse the very same filtered snapshot. No second query, no weak rows
            # counted as matches, and no stale metadata after a review or switch.
            best=sorted(range(len(rows)),key=lambda i:ranked[i][0],reverse=True)[:5]
            suggestions=[(rows[i],None,"weak") for i in best]
        order=list(priority)
        if req.broad:
            order.extend(sorted((i for i in range(len(rows)) if i not in priority),
                                key=lambda i:-ranked[i][0]))
        total=len(order)
        for i in order[first:first+req.size]:
            score,region,passed=ranked[i]
            match="ranked" if passed=="ranked" else ("strong" if passed else "weak")
            if match=="ranked":
                review.setdefault(rows[i]["id"],"语义相关线索，需核对画面中的物品、动作及各自归属。")
            targets.append((rows[i],boxes[i][region] if passed else None,match))
    else:
        targets=[(r,None,None) for r in rows]
    fields=("id","captured_at","camera_id","camera_name","width","height")
    def items(group):
        return [dict({k:r[k] for k in fields},reviewed=bool(r["reviewed"]),box=box,
                     ref=f"SX_{r['id']:06d}",match=match,evidence=review.get(r["id"],"")) for r,box,match in group]
    return dict(items=items(targets),total=total,pool_total=pool_total,strict_total=strict_total,
                suggestions=items(suggestions),review_note=note,enhancement=enhancement,
                negative=engine.negative_query(q),elapsed_ms=round((perf_counter()-tic)*1000,1),parsed=filters)

class Review(BaseModel):
    reviewed: bool

class Export(BaseModel):
    ids: list[int]=Field(min_length=1,max_length=500)
    format: Literal["zip","image"]="zip"

def _cell(s):
    return "'"+s if s.lstrip().startswith(("=","+","-","@")) or s.startswith(("\t","\r","\n")) else s

def create_export(req:Export):
    ids=list(dict.fromkeys(req.ids))
    single=req.format=="image"
    if single and len(ids)!=1:
        raise ValueError("单张导出请选择一张图片")
    with s.LOCK,s.db() as c:
        q=",".join(["?"]*len(ids))
        by_id={r["id"]:r for r in c.execute(f"""SELECT i.*,a.ext FROM images i
            JOIN assets a ON a.digest=i.digest WHERE i.id IN ({q})""",ids)}
        if len(by_id)!=len(ids) or len({r["batch_id"] for r in by_id.values()})!=1:
            raise ValueError("选中图片不在同一批或已删除，请重新选择")
        stamp=datetime.now().strftime("%Y%m%d_%H%M%S")
        fn="Shixun_"+stamp+"_"+uuid4().hex[:8]+(".png" if single else ".zip")
        dest=s.EXPORTS/fn
        try:
            if single:
                shutil.copyfile(s.asset_path(by_id[ids[0]]),dest)
            else:
                stream=io.StringIO(newline="")
                manifest=csv.writer(stream)
                manifest.writerow(["filename","captured_at","camera_id","camera_name","metadata_source","review_status"])
                with zipfile.ZipFile(dest,"x",compression=zipfile.ZIP_STORED) as z:
                    for idx in ids:
                        r=by_id[idx]
                        entry=f"SX_{idx:06d}.png"
                        z.write(s.asset_path(r),entry)
                        manifest.writerow([entry,r["captured_at"],_cell(r["camera_id"]),_cell(r["camera_name"]),
                                           _cell(r["metadata_source"]),"已复核" if r["reviewed"] else "待人工复核"])
                    z.writestr("metadata.csv",stream.getvalue().encode("utf-8-sig"))
            eid=c.execute("INSERT INTO exports(filename,count,created_at,size) VALUES(?,?,?,?)",
                          (fn,len(ids),s.now(),dest.stat().st_size)).lastrowid
            return dict(c.execute("SELECT * FROM exports WHERE id=?",(eid,)).fetchone())
        except Exception:
            dest.unlink(missing_ok=True)
            raise
