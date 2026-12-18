"""Only one writer at a time; publish a new batch only after all files were processed."""
import logging
import shutil
import threading
from time import perf_counter, sleep
from uuid import uuid4
from . import engine, storage as s
from .query import parse_csv

log = logging.getLogger("uvicorn.error")
gate = threading.RLock()
status = {"ready": False, "device": "", "error": "", "job": None}

def running():
    return status["job"] and status["job"]["status"] == "running"

def snapshot():
    with gate, s.db() as c:
        j = status["job"]
        return dict(status,job=dict(j,errors=list(j["errors"])) if j else None,**s.info(c))

def initialize():
    try:
        from .vision_review import enough_commit
        while not enough_commit(2.2):
            with gate:
                status.update(error="本机内存余量偏低。请关闭闲置的大型程序，稍后自动重试。")
            sleep(4)
        with gate:
            status.update(error="")
        engine.load()
        with gate,s.db() as c:
            status.update(device=engine.device_name(),ready=True,error="")
            if s.setting(c,"initialized") is None and not running():
                demo()
    except Exception as err:
        log.exception("启动失败")
        with gate:
            status.update(error=f"加载本地模型或样例失败：{err}")

def demo():
    rows = parse_csv((s.DEMO/"metadata.csv").read_bytes())
    items = [(f.name,f) for f in sorted(s.DEMO.glob("SX*.png"))]
    return submit(items,rows,{},"示例图库 · AI 合成",None,True,None)

def submit(files,rows,defaults,name,bid,is_demo,folder):
    with gate:
        if running():
            raise ValueError("有一项导入正在进行，请等它结束")
        if not files:
            raise ValueError("未找到图片")
        if bid is not None:
            with s.db() as c:
                s.check_batch(c,bid)
        job = dict(id=uuid4().hex,status="running",done=0,total=len(files),message="正在建立本地索引",
                   errors=[],batch_id=bid,elapsed_ms=0)
        status["job"] = job
        thread = threading.Thread(target=_index, args=(job,files,rows,defaults,name,bid,is_demo,folder),
                                  name="image-index",daemon=False)
        thread.start()
        return dict(job)

def _index(job,files,rows,defaults,name,bid,is_demo,folder):
    start=perf_counter()
    prepared=[]
    seen=set()
    rows={k.casefold():v for k,v in rows.items()}
    def elapsed():
        return round((perf_counter()-start)*1000)
    try:
        engine.load()
        for n,(fname,path) in enumerate(files,1):
            try:
                p=s.prepare(fname,path,rows.get(fname.casefold()),defaults,engine)
                if p["digest"] not in seen:
                    prepared.append(p)
                    seen.add(p["digest"])
            except ValueError as err:
                with gate:
                    job["errors"].append(f"第 {n} 张：{err}")
            with gate:
                job.update(done=n,elapsed_ms=elapsed())
        if not prepared:
            raise ValueError("没有可导入的有效图片，请检查文件及时间格式")
        duplicate=len(files)-len(prepared)-len(job["errors"])
        bid=s.commit_batch(prepared,name,bid,is_demo)
        message=f"已完成 {len(prepared)} 张图片的索引"
        if duplicate:
            message+=f"，已去重 {duplicate} 张"
        if job["errors"]:
            message+=f"，跳过 {len(job['errors'])} 张"
        result=dict(status="done",message=message,batch_id=bid)
    except Exception as err:
        log.exception("索引未完成")
        result=dict(status="error",message=str(err) if isinstance(err,ValueError) else "建库失败，请检查模型和本机磁盘空间")
    finally:
        if folder:
            shutil.rmtree(folder,ignore_errors=True)
        try:
            with s.LOCK,s.db() as c:
                s.remove_unused(c)
        finally:
            with gate:
                job.update(**result,elapsed_ms=elapsed())
            log.info("Index %s in %d ms",job["status"],job["elapsed_ms"])
