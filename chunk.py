"""把知識庫（根目錄 13 份共用 .md 和 branches/*.md，清單在 corpus.py）的 Markdown 切成段，輸出 chunks.jsonl。

一段 = 一個 `### ` 標題加它底下的內文。段落 id 用標題而不是流水號，
因為 eval 題庫是拿 id 當答案的：用流水號的話，在檔案中間插一段就會讓
後面所有 id 往後移一位，整份題庫跟著失效。

每份檔案在 `# 標題` 和第一個 `### ` 之間的前言也會輸出成一段。
announcements.md 的前言是「公告與其他說明文件衝突時，以日期較新的為準」，
那是解開停車矛盾的唯一依據，不能丟。

用法：
    python3 chunk.py                # 寫出 chunks.jsonl 並印統計
    python3 chunk.py --check        # 只檢查不寫檔
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from corpus import corpus_files

HERE = Path(__file__).resolve().parent
OUT = HERE / "chunks.jsonl"

LONG = 500   # 超過這個字數就提醒
SHORT = 20   # 低於這個字數就提醒


def parse(path: Path) -> list[dict]:
    """把一份 Markdown 切成段。"""
    stem = path.stem
    chunks: list[dict] = []
    doc_title = ""
    section = ""          # 最近一個 ## 標題
    heading: str | None = None   # 目前這段的 ### 標題
    body: list[str] = []
    preamble: list[str] = []

    def flush() -> None:
        """把累積的內文收成一段。"""
        if heading is None:
            return
        text = "\n".join([heading, *body]).strip()
        chunks.append({
            "file": path.name,
            "section": section,
            "heading": heading,
            "text": text,
        })

    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.rstrip()
        if line.startswith("# ") and not line.startswith("##"):
            doc_title = line[2:].strip()
        elif line.startswith("### "):
            flush()
            heading = line[4:].strip()
            body = []
        elif line.startswith("## "):
            flush()
            heading = None
            body = []
            section = line[3:].strip()
        elif heading is None:
            preamble.append(line)
        else:
            body.append(line)
    flush()

    # 前言（# 標題和第一個 ### 之間）非空就放在最前面當一段
    intro = "\n".join(preamble).strip()
    if intro:
        chunks.insert(0, {
            "file": path.name,
            "section": "",
            "heading": doc_title or stem,
            "text": "\n".join([doc_title, intro]).strip(),
        })

    # 同一份檔案裡標題撞名時加 -2、-3，不默默覆蓋
    seen: dict[str, int] = {}
    for c in chunks:
        key = c["heading"]
        seen[key] = seen.get(key, 0) + 1
        suffix = "" if seen[key] == 1 else f"-{seen[key]}"
        c["id"] = f"{stem}#{key}{suffix}"
        c["chars"] = len(c["text"])

    return chunks


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="只檢查，不寫檔")
    args = ap.parse_args()

    files = corpus_files()
    if not files:
        print("找不到任何 .md", file=sys.stderr)
        return 1

    all_chunks: list[dict] = []
    print("每份檔案的段數：")
    for p in files:
        cs = parse(p)
        all_chunks.extend(cs)
        print(f"  {p.name:<22}{len(cs):>4}")
    print(f"  {'總計':<20}{len(all_chunks):>4}")

    shared = 0
    branch = 0
    for p in files:
        n = len(p.read_text(encoding="utf-8"))
        if p.parent.name == "branches":
            branch = branch + n
        else:
            shared = shared + n
    print(f"原始檔字元數（len）：共用 {shared:,}、分店 {branch:,}、合計 {shared + branch:,}")

    problems: list[str] = []

    ids = [c["id"] for c in all_chunks]
    dupes = {i for i in ids if ids.count(i) > 1}
    if dupes:
        problems.append(f"id 重複：{sorted(dupes)}")

    empty = [c["id"] for c in all_chunks if not c["text"].strip()]
    if empty:
        problems.append(f"空白段落：{empty}")

    long_ones = [(c["id"], c["chars"]) for c in all_chunks if c["chars"] > LONG]
    short_ones = [(c["id"], c["chars"]) for c in all_chunks if c["chars"] < SHORT]

    print()
    print(f"字數：最短 {min(c['chars'] for c in all_chunks)}、"
          f"最長 {max(c['chars'] for c in all_chunks)}、"
          f"平均 {sum(c['chars'] for c in all_chunks) // len(all_chunks)}")
    print(f"{len(all_chunks)} 段的 text 欄位合計 {sum(c['chars'] for c in all_chunks):,} 字（len）")
    print(f"超過 {LONG} 字：{len(long_ones)} 段" +
          (f" → {long_ones}" if long_ones else ""))
    print(f"低於 {SHORT} 字：{len(short_ones)} 段" +
          (f" → {short_ones}" if short_ones else ""))

    if problems:
        print()
        for msg in problems:
            print("錯誤：" + msg, file=sys.stderr)
        return 1

    if args.check:
        print("\n--check：沒有寫檔")
        return 0

    with OUT.open("w", encoding="utf-8") as f:
        for c in all_chunks:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    print(f"\n寫出 {OUT.name}，{len(all_chunks)} 行")
    return 0


if __name__ == "__main__":
    sys.exit(main())
