"""知識庫（語料）有哪些檔：chunk.py 和 check_conflicts.py 都從這裡拿。

語料只有兩部分：根目錄下面列出檔名的 13 份共用 .md，和 branches/ 底下的 .md。
README.md、ABSENT.md 列在 EXCLUDED，刻意不算語料。
根目錄出現其他沒列在 SHARED、也沒列在 EXCLUDED 的 .md，corpus_files() 會報錯，
免得新加的共用檔被默默漏掉，沒有切段、也沒有掃描。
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

# 根目錄裡刻意不算語料的 .md。
EXCLUDED = [
    "ABSENT.md",
    "README.md",
]


def corpus_files() -> list[Path]:
    """回傳語料檔的路徑，照路徑排序。

    共用檔少了任何一份、branches/ 底下沒有 .md，或根目錄有沒列進 SHARED／EXCLUDED 的 .md，就報錯。
    """
    unlisted = sorted(p.name for p in HERE.glob("*.md") if p.name not in SHARED and p.name not in EXCLUDED)
    if unlisted:
        raise ValueError(f"根目錄有沒列在 corpus.py 的 .md：{unlisted}。是語料就加進 SHARED，不是就加進 EXCLUDED")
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
