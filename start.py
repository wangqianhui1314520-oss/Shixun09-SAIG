"""Start the Windows application in a local browser. No online bootstrap."""
import os,sys,socket,webbrowser
from pathlib import Path
from threading import Thread
from time import sleep
from urllib.request import build_opener,ProxyHandler

ROOT=Path(__file__).resolve().parent
os.chdir(ROOT)
sys.path.insert(0,str(ROOT))

os.environ.setdefault("PYTHONUTF8","1")
HOST="127.0.0.1"
PORT=int(os.environ.get("SHIXUN_PORT","19199"))
URL=f"http://{HOST}:{PORT}"
opener=build_opener(ProxyHandler({}))
def ours():
    try:
        with opener.open(URL+"/api/state",timeout=1) as r:
            return b'"shixun09-competition"' in r.read()
    except OSError:
        return False
def launch():
    for _ in range(120):
        if ours():
            webbrowser.open(URL)
            return
        sleep(.25)

if __name__=="__main__":
    if ours():
        if "--no-browser" not in sys.argv:
            webbrowser.open(URL)
        sys.exit()
    with socket.socket() as sock:
        if sock.connect_ex((HOST,PORT)) == 0:
            sys.exit(f"端口 {PORT} 已被其他服务使用。请关闭占用程序或设置 SHIXUN_PORT 后重试。")
    import uvicorn
    print(f"视寻 AI 本地服务  {URL}   按 Ctrl+C 停止服务")
    if "--no-browser" not in sys.argv:
        Thread(target=launch,daemon=True).start()
    uvicorn.run("backend.app:app",host=HOST,port=PORT,access_log=False,proxy_headers=False,log_level="info")
