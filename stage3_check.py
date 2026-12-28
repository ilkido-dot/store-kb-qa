# 新題目的格式檢查：不呼叫 API、不花錢。只印題號和哪裡不對，不印題目內容（量測程式的作者 commit 之前不看題目）
# 用法（在 for rag 資料夾）：py stage3_check.py <lb 資料夾> <題目檔>
import json
import sys
from collections import Counter

import stage3_common as s3

sys.stdout.reconfigure(errors="replace")
if len(sys.argv) != 3:
    sys.exit("用法：py stage3_check.py <lb 資料夾> <題目檔>")
LB, FILE = sys.argv[1:]
s3.check_locked(LB)
try:
    rows = json.loads(s3.read(FILE))
except json.JSONDecodeError as e:
    sys.exit("不是 JSON，第 " + str(e.lineno) + " 行第 " + str(e.colno) + " 個字附近")
bad = s3.check_new(rows)
print("格式、範圍：", "沒有問題" if not bad else str(len(bad)) + " 個問題")
if not bad:
    same = s3.check_same(rows)
    print("跟舊題目、各組句子、薄片、自己彼此重複：", "沒有" if not same else str(len(same)) + " 個")
    draft = s3.check_drafts(LB, rows)
    print("context 產生的草稿跟 context 一致：", "都一致" if not draft else str(len(draft)) + " 題不一致")
    bad = same + draft
    refuse = [x for x in rows if not x["expected_found"]]
    print("題數（給第三方對照，不算錯）：該拒 " + "、".join(k + " " + str(c) for k, c in Counter(x["kind"] for x in refuse).items())
          + "｜別家分店 該拒 " + str(sum(x["branch"] is not None for x in refuse)) + "、該答 " + str(sum(x["branch"] is not None and x["expected_found"] for x in rows))
          + "｜訂位談到一半 該拒 " + str(sum(x["context"] is not None for x in refuse)) + "、該答 " + str(sum(x["context"] is not None and x["expected_found"] for x in rows)))
    print("  五項都給的 " + str(sum(x["context"] is not None and None not in x["context"].values() for x in rows)) + " 題｜該答但沒寫必含字的 " + str(sum(x["expected_found"] and not x["expected_contains"] for x in rows))
          + " 題｜含節日字的：" + ("、".join(x["id"] for x in rows if s3.HOLIDAY.search(x["question"])) or "無"))
for b in bad:
    print("  " + b)
print("sha256（換行換成 LF 之後）：", s3.sha256_lf(FILE))
sys.exit(1 if bad else 0)
