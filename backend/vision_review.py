"""Selective local second opinion. Never change the underlying retrieval cache."""
from collections import OrderedDict
import json
import logging
from pathlib import Path
from queue import Queue, Empty
import re
import subprocess
import threading
from time import perf_counter

from . import engine

ROOT = Path(__file__).resolve().parents[1]
log = logging.getLogger("uvicorn.error")


class Bridge:
    """Keep different Python/ONNX ABIs isolated. Only one tagged call in flight."""
    def __init__(self):
        self.proc = None
        self.device = ""
        self.deferred = False
        self.ready = threading.Event()
        self.lock = threading.Lock()
        self.responses = Queue()
        self.cache = OrderedDict()
        self.pending = None

    def start(self):
        if self.proc is not None and self.proc.poll() is None:
            return
        self.ready.clear()
        self.device = ""
        self.responses = Queue()
        self.pending = None
        folder = ROOT / "vision"
        try:
            self.proc = subprocess.Popen(
                [str(folder/"runtime/python.exe"), "-I", "-B", "-u", "-X", "utf8", "app/recheck.py"],
                cwd=folder, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError:
            log.exception("视觉复核启动失败，保留基础检索")
            self.ready.set()
            return
        threading.Thread(target=self._reader, args=(self.proc,self.responses),
                         name="local-vision-reader",daemon=True).start()

    def _reader(self, proc, responses):
        try:
            for line in proc.stdout:
                data = json.loads(line)
                if data.get("ready"):
                    self.device = data["device"]
                    self.ready.set()
                else:
                    responses.put(data)
        except (OSError, ValueError):
            log.exception("本地视觉进程通信中断")
        finally:
            responses.put({"error":"worker exited"})
            if self.proc is proc:
                self.device = ""
                self.ready.set()

    def stop(self):
        proc, self.proc = self.proc, None
        self.deferred = False
        self.device = ""
        self.ready.clear()
        if proc is not None:
            try:
                proc.stdin.close()
            except OSError:
                pass
            try:
                proc.wait(timeout=6)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=4)
        self.cache.clear()

    def get(self, q, path, until):
        # Paths use the content digest. No batch IDs, timestamps or other mutable state.
        key = (q, str(path))
        if key in self.cache:
            self.cache.move_to_end(key)
            return self.cache[key], True
        # The HTTP deadline may have expired during inference. Drain that
        # job before submitting another, retaining its result under *its*
        # key only. This prevents duplicate work from backing up in stdin.
        if self.pending is not None:
            self._receive(until)
            if key in self.cache:
                return self.cache[key], True
        if not self.ready.wait(max(0, until-perf_counter())) or not self.device:
            raise RuntimeError("worker not ready")
        if not self.proc or self.proc.poll() is not None or until-perf_counter()<1:
            raise RuntimeError("worker unavailable")
        # A late reply must never be interpreted as the next query's result.
        token = str(perf_counter())
        line = json.dumps(dict(query=q, path=str(path), token=token))+"\n"
        self.proc.stdin.write(line.encode("ascii"))
        self.proc.stdin.flush()
        self.pending=(token,key)
        result=self._receive(until)
        if "error" in result:
            raise RuntimeError(result["error"])
        return result, False

    def _receive(self, until):
        token,key=self.pending
        while True:
            result = self.responses.get(timeout=max(0,until-perf_counter()))
            if result.get("token")==token:
                break
            if "token" not in result:
                self.pending=None
                raise RuntimeError("worker closed")
        self.pending=None
        if "error" in result:
            return result
        self.cache[key] = result
        if len(self.cache)>256:
            self.cache.popitem(last=False)
        return result


bridge = Bridge()

def start():
    if json.loads((ROOT/"settings.json").read_text("utf-8-sig")).get("vision_review"):
        # Ordinary searches need neither a second Python nor a large VLM.
        bridge.deferred = True


def enough_commit(required=8):
    import sys
    if sys.platform != "win32":
        return True
    import ctypes as c
    class Memory(c.Structure):
        _fields_=[("length",c.c_uint32),("load",c.c_uint32),
                  ("total",c.c_uint64),("avail",c.c_uint64),
                  ("page",c.c_uint64),("free",c.c_uint64),
                  ("reserve",c.c_uint64*3)]
    st=Memory()
    st.length=c.sizeof(st)
    return not c.windll.kernel32.GlobalMemoryStatusEx(c.byref(st)) or st.free>=required*1024**3


def status(state, message, checked=0, **extra):
    return dict(state=state, message=message, checked=checked, device=bridge.device, **extra)


def evidence(result, neg):
    labels = {"person":"人物","umbrella":"伞","suitcase":"行李箱","bag":"包袋","bicycle":"自行车",
              "motorcycle":"摩托车","dog":"狗","car":"车","book":"书","stroller":"婴儿车",
              "bench":"长椅","cup":"杯子","hat":"帽子","helmet":"头盔","flower":"花"}
    hits = list(dict.fromkeys(labels[d["label"]] for d in result["boxes"] if d["label"] in labels))
    localized = "定位到" + "、".join(hits[:4]) if hits else "没有可靠物体框"
    grade = ("与描述有冲突","与描述相符","证据不足")[result["verdict"]]
    caution = "排除条件请核对原图" if neg else "请核对原图"
    return f"Grounding DINO {localized}；千问判断画面{grade}。{caution}。"


def refine(q, ranked, paths, started, force=False):
    """Small, time-bounded review of unresolved or competing candidates.

    Return a fresh list on change. The original language and the unannotated
    image, not e.g. the photo ID or any labels from an answer key, go to Qwen.
    """
    negative = engine.negative_query(q)
    passed = [i for i, r in enumerate(ranked) if r[2]]
    def skip(msg):
        return ranked, {}, status("skipped",msg)
    if engine._count_conditions(q) and not passed:
        return skip("数量条件保留整图检测结果，请核对遮挡和归属。")
    if len(passed)==1 and not force:
        return skip("基础检索已有单一优先结果。")
    if negative:
        anchor=engine._NEGATION.split(q,1)[0].strip(" ，,、但且的")
        if len(anchor)<3 or not engine._attributes(anchor):
            return skip("排除条件缺少明确主体，仅列复核候选。")
    if not passed and max(r[0] for r in ranked)<.080:
        return skip("没有达到复核门槛的候选。")
    until=started+24
    indices=sorted(passed or range(len(ranked)),key=lambda i:-ranked[i][0])[:2 if passed else 1]
    if bridge.device!="Vulkan · GPU":
        indices=indices[:1]
    # Completed immutable records need not queue behind a slow uncached image.
    cached_rows={i:bridge.cache.get((q,str(paths[i]))) for i in indices}
    need_lock=not all(cached_rows.values())
    if need_lock and not bridge.lock.acquire(timeout=max(0,until-perf_counter())):
        return ranked, {}, status("error","视觉复核繁忙，已使用基础检索。")
    try:
        if bridge.deferred or (bridge.proc is not None and isinstance(bridge.proc.poll(),int)):
            # By the first visual search the base encoder is already resident.
            # Recheck headroom after other applications have released memory.
            if not enough_commit(5.5):
                return ranked,{},status("error","内存余量不足，暂用基础检索。关闭其他模型后重试。")
            bridge.deferred=False
            bridge.start()
        if bridge.proc is None:
            return ranked, {}, status("error","视觉进程未启动，已使用基础检索。")
        # Multi-candidate review only reranks prior matches. Zero-match review
        # requires new corroborating evidence; never pad the list up to five.
        updated=list(ranked)
        info={}
        cached=0
        latency=[]
        for i in indices:
            if info and (bridge.device!="Vulkan · GPU" or until-perf_counter()<max(8,latency[0]/1000+3)):
                break
            if cached_rows[i]:
                result,reused=cached_rows[i],True
            else:
                result,reused=bridge.get(q,paths[i],until)
            cached+=int(reused)
            latency.append(0 if reused else result["ms"])
            info[i]=evidence(result,negative)
            score,region,strong=ranked[i]
            answer=result["verdict"]
            if strong:
                # An uncertain review cannot delete an existing match.
                updated[i]=(score+{1:.024,0:-.024,2:0}[answer],region,True if answer==1 and not negative else strong)
            elif answer==1:
                labels={d["label"] for d in result["boxes"]}
                person=bool(engine._attributes(q) or negative or re.search("人物|行人|穿|衣|背着|戴着",q))
                if labels and (not person or "person" in labels):
                    updated[i]=(score,0,True)
        rescue=not passed and any(item[2] for item in updated)
        msg=("补回待人工复核的匹配线索。" if rescue else
             "请查看卡片中的核验线索。" if len(passed)==1 else
             "已核对前排候选的排序。" if passed else "未获得足够的补充证据。")
        if cached:
            msg+=f"复用 {cached} 张核验记录。"
        return updated,info,status("used","Grounding DINO + 千问 · "+msg,len(info),
                                   cached=cached,inference_ms=sum(latency),rescued=rescue)
    except (Empty,RuntimeError,OSError,KeyError,ValueError,IndexError) as exc:
        log.warning("视觉增强未完成：%s %s",type(exc).__name__,str(exc)[:60])
        msg="复核超时" if isinstance(exc,Empty) else "复核暂不可用"
        return ranked,{},status("error",msg+"，保留基础结果。")
    finally:
        if need_lock:
            bridge.lock.release()
