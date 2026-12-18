"""Start an isolated llama.cpp worker. All paths relative to distribution root."""
from pathlib import Path
import ctypes, os, secrets, socket, subprocess, threading, time, re
import urllib.request
CLIENT=urllib.request.build_opener(urllib.request.ProxyHandler({}))

ROOT = Path(__file__).resolve().parent.parent
MODEL = "models/Qwen3VL-4B-Instruct-Q4_K_M.gguf"
PROJECTOR = "models/mmproj-Qwen3VL-4B-Instruct-F16.gguf"
BINARY = str(ROOT/"bin/llama-server.exe")
HOST = '127.0.0.1'

def job_for(proc):
    # Closing the main console also stops this child, even after a forced exit.
    from ctypes import wintypes as wt
    k=ctypes.WinDLL("kernel32",use_last_error=True)
    k.CreateJobObjectW.restype=wt.HANDLE
    handle=wt.HANDLE(k.CreateJobObjectW(None,None))
    if not handle: return None
    info=ctypes.create_string_buffer(144 if ctypes.sizeof(ctypes.c_void_p)==8 else 112)
    ctypes.c_uint32.from_buffer(info,16).value=0x2000
    if k.SetInformationJobObject(handle,9,info,len(info)) and k.AssignProcessToJobObject(handle,wt.HANDLE(int(proc._handle))):
        return handle
    k.CloseHandle(handle)
    return None

class Worker:
    def __init__(self):
        self.ready=False
        self.message='本地加载中'
        self.engine='llama.cpp · 离线'
        self.proc=None
        self.job=None
        self.done=threading.Event()
        self.key=secrets.token_hex(24)
        self.url=''
        self.thread=threading.Thread(target=self.run,daemon=True)

    def start(self): self.thread.start()
    def cleanup(self):
        self.ready=False
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            self.proc.wait(timeout=8)
        if self.job:
            ctypes.windll.kernel32.CloseHandle(self.job)
            self.job=None

    def stop(self):
        self.done.set()
        self.thread.join(timeout=5)
        self.cleanup()

    def run(self):
        if not all((ROOT/path).is_file() for path in (MODEL,PROJECTOR,BINARY)):
            self.message="文件不全，请解压完整离线包"
            return
        opts=dict(cwd=ROOT,creationflags=subprocess.CREATE_NO_WINDOW)
        candidates=[]
        if '--cpu' not in __import__('sys').argv:
            try:
                raw=subprocess.check_output([BINARY,'--list-devices'],stderr=subprocess.STDOUT,timeout=15,**opts).decode(errors='ignore')
                choices=re.findall(r'(Vulkan\d+): (.+?) \((\d+) MiB',raw)
                if choices:
                    dev,name,_=max(choices,key=lambda d:('nvidia' in d[1].lower() or 'radeon rx' in d[1].lower(),int(d[2])))
                    # Leave headroom for the desktop or another open app.
                    free=8192
                    if 'nvidia' in name.lower():
                        try:
                            free=int(subprocess.check_output(
                                ['nvidia-smi','--query-gpu=memory.free','--format=csv,noheader,nounits'],
                                timeout=4,**opts).splitlines()[0])
                        except Exception: pass
                    if free>=4200:
                        candidates.append(('Vulkan · GPU',['--device',dev,'-ngl','99']))
                    elif free>=1650:
                        candidates.append(('Vulkan + CPU',['--device',dev,'-ngl','3','-t','6']))
            except Exception: pass
        candidates.append(('CPU · 离线',['--device','none','-ngl','0','--no-mmproj-offload','-t','6']))
        for label,args in candidates:
            if self.done.is_set(): break
            self.engine=label
            self.message="加载中 · "+label.split(' ')[0]
            with socket.socket() as s:
                s.bind((HOST,0))
                port=str(s.getsockname()[1])
            self.url='http://'+HOST+':'+port
            cmd=[BINARY,'-m',MODEL,'--mmproj',PROJECTOR,'--offline','-c','2048','-b','256','-ub','128',
                 '--no-webui','--no-slots','--cache-ram','0','-np','1','--host',HOST,'--port',port,
                 '--api-key',self.key,'--no-warmup',*args]
            try:
                self.proc=subprocess.Popen(cmd,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL,**opts)
                self.job=job_for(self.proc)
                until=time.monotonic()+160
                while not self.done.wait(.4) and self.proc.poll() is None:
                    if self.ready: continue
                    if time.monotonic()>until: break
                    try:
                        with CLIENT.open(self.url+'/health',timeout=1) as r:
                            if r.status==200:
                                self.ready=True
                                self.message='就绪'
                    except OSError: pass
            except Exception as exc:
                print("Local engine:",type(exc).__name__,file=__import__("sys").stderr,flush=True)
            finally:
                self.cleanup()
        self.message="加载失败，请检查模型文件、内存与驱动"

