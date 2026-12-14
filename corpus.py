"""知識庫（語料）有哪些檔：chunk.py 和 check_conflicts.py 都從這裡拿。

語料只有兩部分：根目錄下面列出檔名的 13 份共用 .md，和 branches/ 底下的 .md。
README.md、ABSENT.md 或之後新加的其他 .md 都不算語料，不會被切段，也不會被掃描。
"""
from __future__ import annotations

from pathlib import Path

HERE = Path(__file__).resolve().parent

SHARED = [
    "allergens.md",
    "announcements.md",
    "booking-rules.md",
    "chain.md",
    "dietary.md",
    "events.md",
    "faq.md",
    "menu.md",
    "parking.md",
    "performances.md",
    "policies.md",
    "rooms.md",
    "store-info.md",
]


def corpus_files() -> list[Path]:
    """回傳語料檔的路徑，照路徑排序。共用檔少了任何一份、或 branches/ 底下沒有 .md，就報錯。"""
    files = []
    for name in SHARED:
        p = HERE / name
        if not p.is_file():
            raise FileNotFoundError(f"找不到共用語料檔：{name}")
        files.append(p)
    branch_files = list((HERE / "branches").glob("*.md"))
    if not branch_files:
        raise FileNotFoundError("branches/ 底下沒有 .md")
    return sorted(files + branch_files)
