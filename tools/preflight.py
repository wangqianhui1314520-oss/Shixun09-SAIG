"""Read-only, offline distribution checks. No backend, third-party imports or model loading."""
import argparse
import ast
import csv
import hashlib
from html.parser import HTMLParser
from importlib.metadata import distributions
import json
import os
from pathlib import Path
import re
import shutil
import sys
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web/dist"
SITE = ROOT / "runtime/Lib/site-packages"
VISION = ROOT / "vision"
MANIFEST = ROOT / "tools/weights.sha256"
# Size checks detect truncated weights without reading them. Only --full verifies content.
SIZES = {
    "models/siglip2/model.safetensors": 1500800904,
    "models/blip/pytorch_model.bin": 895139697,
    "models/rtdetr/model.safetensors": 80904152,
    "vision/models/Qwen3VL-4B-Instruct-Q4_K_M.gguf": 2497281664,
    "vision/models/mmproj-Qwen3VL-4B-Instruct-F16.gguf": 836180256,
    "vision/models/grounding-dino-tiny/model.onnx": 203824675,
}


def require(path):
    if not path.is_file() or not path.stat().st_size:
        raise ValueError(f"缺少文件或文件为空：{path.relative_to(ROOT)}")


def cpu():
    if sys.platform != "win32" or sys.maxsize <= 2**32 or sys.version_info[:2] != (3, 12):
        raise ValueError("请使用随包的 Windows x64 Python 3.12 运行。")
    print(f"  CPU：{os.getenv('PROCESSOR_IDENTIFIER', 'x64')}，逻辑处理器 {os.cpu_count() or '未知'} 个")
    print(f"  Python {sys.version.split()[0]}，64 位；仅静态检查，不测试推理性能。")


def storage():
    # Mirrors backend/storage.py, without importing it or creating the catalog.
    local = Path(os.environ.get("LOCALAPPDATA") or Path.home())
    target = (ROOT / (os.environ.get("SHIXUN_DATA") or local / "Shixun09/competition")).resolve()
    parent = next((p for p in (target, *target.parents) if p.exists()), None)
    if parent is None or not parent.is_dir():
        raise ValueError(f"数据路径不可用：{target}")
    free = shutil.disk_usage(parent).free / 1024**3
    print(f"  数据目录：{target}；所在卷可用 {free:.2f} GiB（未试写）")
    if free < 2:
        print("  [提醒] 空间偏少，批量导入和打包导出前建议预留至少 2 GiB。")


def application():
    for name in ("start.cmd", "runtime/python.exe", "runtime/python312.dll", "runtime/DLLs/_sqlite3.pyd",
                 "runtime/DLLs/sqlite3.dll", "docs/图片清单模板.csv"):
        require(ROOT / name)
    modules = ("__init__", "app", "engine", "indexing", "query", "retrieval", "service",
               "storage", "verifier", "vision_review")
    for path in [ROOT / "start.py", *(ROOT / "backend" / (name + ".py") for name in modules)]:
        require(path)
        ast.parse(path.read_bytes(), filename=str(path))
    config = json.loads((ROOT / "settings.json").read_text(encoding="utf-8-sig"))
    if not isinstance(config, dict) or not isinstance(config.get("use_regions"), bool):
        raise ValueError("settings.json 缺少布尔值 use_regions。")
    if config.get("retrieval") != "hybrid":
        print("  [提醒] 当前设置未启用多路检索。")
    if not config.get("vision_review"):
        print("  [提示] 当前设置未启用按需千问复核。")
    demo = ROOT / "demo_images"
    with (demo / "metadata.csv").open(encoding="utf-8-sig", newline="") as source:
        names = [row["filename"] for row in csv.DictReader(source)]
    if not names or sorted(names) != sorted(p.name for p in demo.glob("SX*.png")):
        raise ValueError("demo_images 示例图与 metadata.csv 不一致。")
    for name in names:
        require(demo / name)
    print(f"  后端语法、配置、模板和 {len(names)} 张示例图路径已检查。")


def packages():
    def key(name):
        return re.sub(r"[-_.]+", "-", name.lower())

    versions = {key(d.name): d.version for d in distributions(path=[str(SITE)]) if d.name}
    locked = {}
    for line in (ROOT / "requirements.lock").read_text(encoding="utf-8-sig").splitlines():
        if line.strip() and not line.startswith("#"):
            name, version = line.strip().split("==")
            locked[key(name)] = version
    if not {"torch", "transformers", "pillow", "fastapi", "uvicorn"} <= locked.keys():
        raise ValueError("requirements.lock 缺少核心包版本。")
    diff = [f"{n} 需要 {v}，实际 {versions.get(n, '缺失')}" for n, v in locked.items()
            if versions.get(n) != v]
    if diff:
        raise ValueError("；".join(diff))
    for name in ("torch", "torchvision", "transformers", "numpy", "PIL", "fastapi", "uvicorn",
                 "python_multipart", "pydantic", "tokenizers", "safetensors", "sentencepiece"):
        require(SITE / name / "__init__.py")
    require(SITE / "torch/lib/torch_cpu.dll")
    require(SITE / "PIL/_imaging.cp312-win_amd64.pyd")
    print(f"  requirements.lock 中 {len(locked)} 个包的安装版本一致；未加载第三方模块。")


class Assets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.refs = []

    def handle_starttag(self, tag, attrs):
        if tag in ("link", "script", "img"):
            attr = "href" if tag == "link" else "src"
            if value := dict(attrs).get(attr):
                self.refs.append(value)


def frontend():
    parser = Assets()
    parser.feed((WEB / "index.html").read_text(encoding="utf-8-sig"))
    parser.close()
    paths = set()
    for ref in parser.refs:
        url = urlsplit(ref)
        path = (WEB / unquote(url.path).lstrip("/")).resolve()
        if url.scheme or url.netloc or not path.is_relative_to(WEB):
            raise ValueError(f"非站内静态引用：{ref}")
        require(path)
        paths.add(path)
    if not {".js", ".css"} <= {p.suffix for p in paths}:
        raise ValueError("web/dist/index.html 缺少脚本或样式表引用。")
    # Vite bundles the guide's sample images as hashed asset URLs inside JS.
    linked = set()
    for path in paths:
        if path.suffix in (".js", ".css"):
            linked.update(re.findall(r"/assets/([A-Za-z0-9_.-]+\.(?:png|jpe?g|svg|webp|woff2?))",
                                     path.read_text(encoding="utf-8")))
    for name in linked:
        require(WEB / "assets" / name)
    print(f"  首页 {len(paths)} 项直接引用，脚本与样式中 {len(linked)} 项静态素材。")


def read_manifest():
    expected = {}
    for no, line in enumerate(MANIFEST.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        match = re.fullmatch(r"([0-9a-f]{64})  ((?:vision/)?models/[\w./-]+)", line)
        if not match or ".." in match[2] or match[2] in expected:
            raise ValueError(f"weights.sha256 第 {no} 行格式错误或重复。")
        expected[match[2]] = match[1]
    if len(expected) != 29 or not SIZES.keys() <= expected.keys():
        raise ValueError("weights.sha256 不完整：应有 20 项基础文件和 9 项可选文件。")
    return expected


def weights(full):
    expected = read_manifest()
    roots = [ROOT / "models"]
    if VISION.exists():
        roots.append(VISION / "models")
        for name in ("runtime/python.exe", "runtime/python314.dll", "runtime/python314.zip",
                     "runtime/packages/onnxruntime/capi/onnxruntime_pybind11_state.pyd",
                     "app/recheck.py", "app/engine.py", "app/grounding.py",
                     "bin/llama-server.exe", "bin/llama.dll", "bin/mtmd.dll"):
            require(VISION / name)
    else:
        print("  [提示] 未安装可选 vision 目录，跳过千问和定位器检查。")
        expected = {p: digest for p, digest in expected.items() if p.startswith("models/")}
    extras = sorted(p.relative_to(ROOT).as_posix() for folder in roots for p in folder.rglob("*")
                    if p.is_file() and p.relative_to(ROOT).as_posix() not in expected)
    failed = []
    for name in [*expected, *extras]:
        path = ROOT / name
        try:
            require(path)
            if name in SIZES and path.stat().st_size != SIZES[name]:
                raise ValueError(f"文件大小与发布版不符：{name}")
            if full:
                print(f"  [读取] {name}", flush=True)
                with path.open("rb") as stream:
                    actual = hashlib.file_digest(stream, "sha256").hexdigest()
                if name in expected and actual != expected[name]:
                    raise ValueError(f"SHA-256 不符：{name}，实际 {actual}")
                if name not in expected:
                    print(f"  [未收录] {actual}  {name}（仅列出本地摘要，未比对）")
            elif name not in expected:
                print(f"  [未收录] {name}（无固定上游摘要）")
        except (OSError, ValueError) as err:
            failed.append(str(err))
    if failed:
        raise ValueError("；".join(failed))
    result = "SHA-256 一致" if full else "路径和主权重大小正常，未计算哈希"
    print(f"  清单内 {len(expected)} 项：{result}；另有 {len(extras)} 项未收录。")


def main():
    parser = argparse.ArgumentParser(description="视寻 AI · 便携离线自检（不启动模型，不访问网络或图库）")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--full", action="store_true", help="逐个读取模型文件并核对 SHA-256，耗时较长")
    mode.add_argument("--quick", action="store_true", help="仅检查路径、版本和大小（默认）")
    args = parser.parse_args()
    print("视寻 AI · 离线环境自检 | " + ("完整校验" if args.full else "快速检查"))
    failed = 0
    for title, check in (("运行平台", cpu), ("数据盘", storage), ("程序与示例", application),
                         ("依赖版本", packages), ("前端资源", frontend),
                         ("模型文件", lambda: weights(args.full))):
        try:
            check()
            print(f"[通过] {title}")
        except (OSError, ValueError, KeyError, SyntaxError, csv.Error) as err:
            failed += 1
            print(f"[失败] {title}：{err}")
    print(f"自检结束：{failed} 项失败。" if failed else "自检通过。此检查未运行实际检索。")
    if not args.full:
        print("如需逐项核对模型摘要，请在终端运行：环境自检.cmd --full")
    return int(bool(failed))


if __name__ == "__main__":
    sys.exit(main())
