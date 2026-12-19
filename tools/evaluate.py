"""Run the fixed, labelled development set against an already running local app.

    python tools/evaluate.py [--url http://127.0.0.1:19009]

SHIXUN_DATA must point at the same catalog directory as the app. The report
measures API processing time only; it is not a blind or browser-latency test.
"""
import argparse
import csv
import json
import os
import sqlite3
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


ROOT = Path(__file__).resolve().parents[1]
DB = Path(os.environ.get("SHIXUN_DATA", ROOT / "data")).resolve() / "catalog.sqlite3"
REPORT = ROOT / "docs" / "检索自测结果.csv"
ANSWERS = {
    "01": ("SX003",), "02": ("SX004",), "03": ("SX001",), "04": ("SX005",),
    "05": ("SX006",), "06": ("SX007",), "07": ("SX008",),
    "08": ("SX001", "SX011"),  # SX010 at exactly 15:00:00 is not "after 15:00".
    "09": ("SX009",), "10": ("SX012",),
}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def local_api(url):
    parts = urlsplit(url)
    if parts.scheme != "http" or parts.hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("--url 必须为本机 HTTP 服务地址")
    client = build_opener(ProxyHandler({}), NoRedirect())

    def request(path, payload=None):
        data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = Request(url.rstrip("/") + path, data=data, headers={"Content-Type": "application/json"})
        with client.open(req, timeout=180) as response:
            return json.load(response)

    return request


def image_ids(batch_id):
    # The local SQLite lookup is independent of file order and auto-increment IDs.
    originals = {sha256(p.read_bytes()).hexdigest(): p.stem
                 for p in (ROOT / "demo_images").glob("SX[0-9][0-9][0-9].png")}
    with closing(sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True)) as db:
        rows = db.execute("SELECT id,digest FROM images WHERE batch_id=?", (batch_id,)).fetchall()
    if not rows or {digest for _, digest in rows} != set(originals):
        raise ValueError("演示批次与本机样例不一致，请检查 SHIXUN_DATA 并等待完整建库后重试")
    return {key: originals[digest] for key, digest in rows}


def evaluate(api):
    with (ROOT / "tests" / "cases.csv").open(encoding="utf-8-sig", newline="") as stream:
        cases = list(csv.DictReader(stream))
    if sorted(row["编号"] for row in cases) != sorted(ANSWERS):
        raise ValueError("tests/cases.csv 应含编号 01 至 10 的十条开发用例")
    batch = next((b for b in api("/api/state")["batches"] if b["is_demo"]), None)
    if not batch:
        raise ValueError("尚无演示批次，请先在本机应用中完成演示图库建库")
    names = image_ids(batch["id"])
    if set().union(*ANSWERS.values()) - set(names.values()):
        raise ValueError("演示批次中缺少预标注正例，请恢复完整样例")

    for row in cases:
        number = row["编号"]
        result = api("/api/search", {"batch_id": batch["id"], "query": row["中文描述"], "size": 5})
        top = [names[item["id"]] for item in result["items"][:5]]
        rank = next((i for i, name in enumerate(top, 1) if name in ANSWERS[number]), None)
        notes = ["固定合成图库开发自测，非盲测"]
        if result["pool_total"] < 5:
            notes.append(f"元数据筛选后仅 {result['pool_total']} 张，不足 5 张")
        elif len(top) < 5:
            notes.append(f"优先匹配 {len(top)} 张，不足 5 张")
        if number == "08" and "SX010" in top:
            notes.append("异常：返回了恰好 15:00:00 的 SX010")
        ms = float(result["elapsed_ms"])
        row.update({
            "测试批次": f"演示批次 {batch['id']}（{len(names)} 张）",
            "测试方案": "B · 整图与局部 + BLIP 核验",
            "预先标注正确图编号(用分号分隔)": ";".join(ANSWERS[number]),
            **{f"返回第{i}名": name for i, name in enumerate(top + [""] * (5 - len(top)), 1)},
            "首个正确排名": rank or "", "前5命中(1或0)": int(rank is not None),
            "查询秒数": ms / 1000, "建库秒数": "", "备注": "；".join(notes),
            "筛选后总数": result["pool_total"], "优先匹配数": result["strict_total"], "API耗时(ms)": ms,
        })
        print(f"{number}  候选 {result['total']:>2}  前五 {' '.join(top) or '无'}"
              f"  首中 {rank or '未命中'}  API {ms:g} ms")
    return cases


def main():
    parser = argparse.ArgumentParser(description="视寻 AI 固定演示图库开发自测（非盲测）")
    parser.add_argument("--url", default="http://127.0.0.1:19009", help="已启动的本机后端地址")
    args = parser.parse_args()
    try:
        rows = evaluate(local_api(args.url))
        REPORT.parent.mkdir(exist_ok=True)
        with REPORT.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    except (OSError, ValueError, KeyError, sqlite3.Error, csv.Error) as exc:
        parser.exit(1, f"自测失败：{exc}\n")
    hits = sum(r["前5命中(1或0)"] for r in rows)
    slowest = max(r["API耗时(ms)"] for r in rows)
    print(f"开发自测（非盲测）：Hit@5 = {hits}/{len(rows)}，最慢 API 耗时 {slowest:g} ms\n{REPORT}")


if __name__ == "__main__":
    main()
