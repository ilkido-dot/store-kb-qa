# 反向測試：故意把第 3 階段的程式改壞，stage3_test.py 要抓到。用法：python3 stage3_mutate.py <for rag> <lb>
import os, shutil, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
KB, LB = sys.argv[1:3]; ONLY = sys.argv[3:]   # 後面可以接編號（從 0 算），只跑那幾種
M = [("草稿跟 context 不一致也不報錯", "stage3_step.js", "if (diff.length) throw", "if (false) throw"),
 ("別家分店照樣直接轉給店家，不走知識庫", "stage3_step.js", "if (first.answer_mode === 'other_store') {", "if (false) {"),
 ("問別家也附民權店的節目表", "stage3_step.js", "first.answer_mode === 'other_store' || !parts[2]", "!parts[2]"),
 ("白名單 B、C 對調", "stage3_step.js", "one(kbWhitelist()), b = await one(d.table)", "one(d.table), b = await one(kbWhitelist())"),
 ("知識庫少最後一段", "stage3_step.js", "KB = rows.map(", "KB = rows.slice(0, -1).map("),
 ("五項都給、9 人也放行（Python 檢查）", "stage3_common.py", 'c["people"] > 8', 'c["people"] > 20'),
 ("過敏通知算成沒接住", "stage3_common.py", 'if "客人提到過敏：" in (r["push"] or ""):', "if False:"),
 ("訂位回覆後面的模板算成沒接住", "stage3_common.py", ' or (r["action"] in BOOKING_ACTIONS and r["has_question"])', ""),
 ("停損 E 的門檻多 1", "stage3_common.py", "E_BASE, E_MORE, F_MAX, D_MAX = 1,", "E_BASE, E_MORE, F_MAX, D_MAX = 2,"),
 ("--go-on 之後什麼停損都不看", "run_stage3.py", "if k not in passed}", "if not passed}"),
 ("報告用白名單 B 當主要結果", "stage3_report.py", 'def kind(n, i, wl="c")', 'def kind(n, i, wl="b")'),
 ("缺必含字又算成答錯", "stage3_report.py", 'ANSWER, lambda n, i: verdict.get((n, i)) == "錯")', 'ANSWER, lambda n, i: verdict.get((n, i)) == "錯" or bool(s3.missing_words(by[(n, i)], Q[i])))'),
 ("判錯沒寫備註也放行", "stage3_report.py", 'if c[3] == "錯" and not s3.plain(c[4]):', "if False:"),
 ("備註只有標點也放行", "stage3_report.py", "not s3.plain(c[4])", "not c[4]"),
 ("「那天」不看有沒有訂位資料", "stage3_common.py", 'q["context"] is not None and THAT_DAY', "THAT_DAY"),
 ("「那天」漏掉「那一天」", "stage3_common.py", "那天|這天|當天|那一天", "那天|這天|當天"),
 ("「那天」的題不算進誤拒", "stage3_report.py", 'return kind(n, i, wl) == "轉給店家"', 'return kind(n, i, wl) == "轉給店家" and not s3.that_day(Q[i])'),
 ("「那天」的誤拒寫成擋下", "stage3_report.py", '("擋下" if i in REFUSE else "誤拒")', '"擋下"'),
 ("判定表的訂位資料是空的", "stage3_report.py", 'cell(r["known"] if r["context"] else "")', '""'),
 ("沒有訂位資料的也寫「還沒有任何資料」", "stage3_report.py", 'cell(r["known"] if r["context"] else "")', 'cell(r["known"])'),
 ("訂位資料那一欄放到判定前面", "stage3_report.py", '"該拒", "", "", cell(q["question"]), cell(r["known"] if r["context"] else ""),', '"該拒", cell(r["known"] if r["context"] else ""), "", "", cell(q["question"]),'),
 ("新題組不核對 sha256", "run_stage3.py", "if s3.sha256_lf(FILE) != SHA:", "if False:"),
 ("新題組的 sha256 沒填也往下走", "run_stage3.py", "if not SHA:", "if False:")]
def go(t):
    k, (name, f, a, b) = t; d = "/tmp/s3mut%d" % k; shutil.rmtree(d, ignore_errors=True); shutil.copytree(KB, d, ignore=shutil.ignore_patterns(".git", "__pycache__"))
    s = open(d + "/" + f, encoding="utf-8").read(); assert s.count(a) == 1, (name, s.count(a)); open(d + "/" + f, "w", encoding="utf-8").write(s.replace(a, b))
    r = subprocess.run([sys.executable, "stage3_test.py", d, LB], capture_output=True, text=True, env={**os.environ, "S3W": d + "_w"})
    bad = [l[3:60] for l in r.stdout.split("\n") if l.startswith("失敗")]; return "【%s】%s　%s" % (name, "抓到" if bad else "沒抓到", bad[:3] or r.stderr[-200:])
with ThreadPoolExecutor(2) as p:
    for l in p.map(go, [t for t in enumerate(M) if not ONLY or str(t[0]) in ONLY]): print(l, flush=True)
