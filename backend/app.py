from contextlib import asynccontextmanager
from pathlib import Path
import os
import shutil
import tempfile
import threading
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import indexing as ix, storage as s, vision_review
from .query import parse_csv
from .service import Search, Review, Export, search, create_export

@asynccontextmanager
async def lifespan(app):
    s.init()
    vision_review.start()
    thread=threading.Thread(target=ix.initialize, name="load-local-models",daemon=True)
    thread.start()
    try:
        yield
    finally:
        vision_review.bridge.stop()

app=FastAPI(title="视寻 AI",lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)
app.add_middleware(TrustedHostMiddleware,allowed_hosts=["127.0.0.1","localhost","testserver"])

@app.middleware("http")
async def local_only(req:Request,call_next):
    origin=req.headers.get("origin","")
    if (origin and origin!=f"http://{req.headers.get('host')}") or req.headers.get("sec-fetch-site")=="cross-site":
        return JSONResponse({"detail":"请通过本机页面访问"},403)
    length=req.headers.get("content-length","0")
    if not length.isdecimal() or int(length)>1024**3+4*1024**2:
        return JSONResponse({"detail":"单批图片总量不可超过 1 GB"},413)
    response=await call_next(req)
    response.headers["Content-Security-Policy"]="default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; object-src 'none'; frame-ancestors 'none'; connect-src 'self'; base-uri 'self'; form-action 'self'"
    response.headers["Cache-Control"]="no-store"
    response.headers["Cross-Origin-Resource-Policy"]="same-site"
    response.headers["X-Content-Type-Options"]="nosniff"
    response.headers["Referrer-Policy"]="no-referrer"
    return response

@app.exception_handler(ValueError)
async def invalid(req,err):
    return JSONResponse({"detail":str(err)},400)

@app.exception_handler(RequestValidationError)
async def invalid_input(req,err):
    return JSONResponse({"detail":"请检查文件选择、筛选条件和输入格式"},422)

@app.get("/api/state")
def state():
    return dict(ix.snapshot(),edition="shixun09-competition",vision_device=vision_review.bridge.device)

@app.post("/api/search")
def find(request:Search):
    if request.query.strip() and not ix.status["ready"]:
        raise HTTPException(503,"本地模型尚未就绪，请稍后再搜索")
    try:
        return search(request)
    except FileNotFoundError:
        raise HTTPException(409,"图库内容已变化，请刷新后重新查询")
    except RuntimeError as err:
        if str(err).startswith(("缺少 BLIP", "BLIP 权重")):
            raise HTTPException(503,str(err))
        raise HTTPException(503,"本地图文核验未完成，请检查模型文件和可用内存后重试")

@app.get("/api/template.csv")
def template():
    return FileResponse(s.ROOT/"docs"/"图片清单模板.csv",media_type="text/csv",filename="metadata.csv")

@app.post("/api/import")
def upload(files:list[UploadFile]=File(...),csv_file:UploadFile|None=File(None),
           batch_id:int|None=Form(None),name:str=Form(""),camera_id:str=Form(""),
           camera_name:str=Form(""),captured_at:str=Form("")):
    if not ix.status["ready"]:
        raise ValueError("本地模型准备中，请稍后导入")
    if ix.running():
        raise ValueError("请等待上一批导入完成")
    if not 1<=len(files)<=500 or sum(f.size or 0 for f in files)>1024**3:
        raise ValueError("一次可导入 1 至 500 张、总计不超过 1 GB")
    if any((f.size or 0)>s.MAX_FILE for f in files):
        raise ValueError("图片大小不能超过 25 MB")
    if csv_file and (csv_file.size or 0)>2*1024**2:
        raise ValueError("CSV 最大 2 MB")
    raw=csv_file.file.read() if csv_file else b""
    rows=parse_csv(raw)
    inputs=[]
    names=set()
    defaults=dict(camera_id=camera_id.strip(),camera_name=camera_name.strip(),captured_at=captured_at.strip())
    folder=Path(tempfile.mkdtemp(dir=s.STAGING))
    try:
        for i,f in enumerate(files):
            base=(f.filename or "").replace("\\","/").split("/")[-1]
            if not base or base.casefold() in names:
                raise ValueError("本次上传中有空文件名或同名文件，请先分别命名")
            names.add(base.casefold())
            dst=folder/str(i)
            with dst.open("xb") as out:
                shutil.copyfileobj(f.file,out,length=1024**2)
            inputs.append((base,dst))
        if raw and not names.intersection(k.casefold() for k in rows):
            raise ValueError("CSV 文件名与选中图片均不匹配，请核对 filename 列")
        return ix.submit(inputs,rows,defaults,name.strip()[:80],batch_id,False,folder)
    except Exception:
        shutil.rmtree(folder,ignore_errors=True)
        raise

@app.post("/api/demo")
def demo():
    if not ix.status["ready"]:
        raise ValueError("本地模型准备中，请稍后重试")
    return ix.demo()

@app.post("/api/batches/{bid}/activate")
def activate(bid:int):
    with s.db() as c:
        s.check_batch(c,bid)
        s.update(c,"active",bid)
    return {"ok":True}

@app.get("/api/images/{iid}")
def image(iid:int,thumb:bool=False):
    with s.db() as c:
        row=c.execute("SELECT a.digest,a.ext FROM images i JOIN assets a ON i.digest=a.digest WHERE i.id=?",(iid,)).fetchone()
        if not row or not s.asset_path(row,thumb).is_file():
            raise HTTPException(404,"图片不存在")
        return FileResponse(s.asset_path(row,thumb))

@app.post("/api/images/{iid}/review")
def review(iid:int,r:Review):
    with s.db() as c:
        if not c.execute("UPDATE images SET reviewed=? WHERE id=?",(int(r.reviewed),iid)).rowcount:
            raise HTTPException(404,"图片已删除")
    return {"ok":True}

def _delete(table,i):
    with ix.gate,s.LOCK:
        if ix.running():
            raise ValueError("请在完成建库后再删除")
        with s.db() as c:
            if not c.execute(f"DELETE FROM {table} WHERE id=?",(i,)).rowcount:
                raise HTTPException(404,"该记录已删除")
            if table=="batches" and str(i)==s.setting(c,"active"):
                s.update(c,"active",0)
        with s.db() as c:
            s.remove_unused(c)
    return {"ok":True}

@app.delete("/api/images/{iid}")
def delete_image(iid:int):
    return _delete("images",iid)

@app.delete("/api/batches/{bid}")
def delete_batch(bid:int):
    return _delete("batches",bid)

@app.get("/api/exports")
def history():
    with s.db() as c:
        return [dict(r) for r in c.execute("SELECT * FROM exports ORDER BY id DESC")]

@app.post("/api/exports")
def export(req:Export):
    return create_export(req)

def _export_file(c,eid):
    row=c.execute("SELECT filename FROM exports WHERE id=?",(eid,)).fetchone()
    if not row:
        raise HTTPException(404,"没有此导出记录")
    return s.EXPORTS/row[0]

@app.get("/api/exports/{eid}")
def download(eid:int):
    with s.db() as c:
        file=_export_file(c,eid)
        if not file.is_file():
            raise HTTPException(404,"文件已移走，请重新导出")
        return FileResponse(file,filename=file.name)

@app.delete("/api/exports/{eid}")
def delete_export(eid:int):
    with s.LOCK,s.db() as c:
        file=_export_file(c,eid)
        try:
            file.unlink(missing_ok=True)
        except PermissionError:
            raise ValueError("文件使用中，请先关闭文件")
        c.execute("DELETE FROM exports WHERE id=?",(eid,))
    return {"ok":True}

app.mount("/",StaticFiles(directory=s.ROOT/"web"/"dist",html=True),name="web")
