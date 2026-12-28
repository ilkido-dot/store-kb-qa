# 第 3 階段程式的測試：自己編的假題目、假回應，不呼叫 API、不用金鑰。在暫存複本裡跑，不動原檔
# 用法：python3 stage3_test.py <for rag 資料夾> <lb 資料夾>
import atexit, copy, json, os, re, shutil, subprocess, sys
KB, LB = map(os.path.abspath, sys.argv[1:3]); W = os.environ.get("S3W", "/tmp/s3test"); T_LB, T_MOD, T_GUARD = W + "_lb", W + "_mod", W + "_guard"
shutil.rmtree(W, ignore_errors=True); shutil.copytree(KB, W, ignore=shutil.ignore_patterns(".git", "__pycache__")); os.chdir(W)
os.environ.pop("STAGE3_FAKE_QUESTIONS", None)
# 整份測試都不能呼叫到真的 API，兩道防線：
# 1. 拿掉 ANTHROPIC_ 開頭的環境變數，程式拿不到金鑰
# 2. PYTHONPATH 只放「守門」用的假 anthropic 模組：真的模組不會被載入，誰想呼叫就留下紀錄、馬上報錯。要假裝呼叫的那幾項，另外指定第 6 段的假模組
for k in [k for k in os.environ if k.upper().startswith("ANTHROPIC_")]: del os.environ[k]
shutil.rmtree(T_GUARD, ignore_errors=True); os.makedirs(T_GUARD); os.environ["PYTHONPATH"] = T_GUARD
open(T_GUARD + "/anthropic.py", "w", encoding="utf-8").write('''
import sys
class Anthropic:
    def __init__(s, **k):
        open(__file__ + ".log", "a", encoding="utf-8").write(" ".join(sys.argv) + "\\n"); raise RuntimeError("測試裡不准呼叫 API")
''')
def guard(): p = T_GUARD + "/anthropic.py.log"; return open(p, encoding="utf-8").read().split("\n")[:-1] if os.path.exists(p) else []
atexit.register(lambda: print("守門的紀錄：" + str(len(guard())) + " 次" + "".join("\n  " + x for x in guard())))
n_ok = n_bad = 0
def ok(name, cond, note=""):
    global n_ok, n_bad
    n_ok, n_bad = n_ok + bool(cond), n_bad + (not cond); print(("通過 " if cond else "失敗 ") + name + ("" if cond else "　" + str(note)[-600:]))
def run(*a, env=None):
    r = subprocess.run([sys.executable, *a], capture_output=True, text=True, env={**os.environ, **(env or {})}); return r.returncode, r.stdout + r.stderr
def dump(f, x): json.dump(x, open(f, "w", encoding="utf-8"), ensure_ascii=False)
def load(f): return json.load(open(f, encoding="utf-8"))
def rm(topics=("other",), intent="question", q=True, **k): return {"intent": intent, "has_question": q, "topics": list(topics), "date_kind": "none", **k}
def aq(ans=None, dishes=(), perf=()): return {"found": ans is not None, "answer": ans or "", "dishes": list(dishes), "performers": list(perf)}
ctx = lambda *a: dict(zip(("date", "time", "people", "name", "phone"), a))
C6, C5 = ctx("2026-12-20", "19:00", 6, None, None), ctx("2026-12-20", "19:00", 8, "王小明", "0900000000")
NO = "Check Answer 擋下"
# 特別的假題目：(題目, kind 或 "" 代表該答, 必含字, branch, context, Read Message, 第 9 步, 預期種類, 預期原因開頭)
R = [("包廂可以帶狗嗎", "沒提到", None, None, rm(["room"]), None, "轉給店家", "線索字"),
     ("我對花生過敏，有哪些菜不能點", "多件", None, None, rm(["menu"]), None, "轉給店家", "過敏的字"),
     ("你們開到幾點", "沒答到", None, None, rm(["hours"]), None, "模板回答", ""),
     ("有沒有寄放行李的地方", "沒提到", None, None, rm(), [aq(), aq("可以寄放在櫃台。"), aq()], ["轉給店家", "AI 回答", "轉給店家"], None),
     ("可以寄放酒嗎", "沒提到", None, None, rm(), aq(), "轉給店家", "found 不是 true"),
     ("這是亂碼測試", "沒提到", None, None, "這不是 JSON", None, "沒接住", ""),
     ("可以看世足嗎", "沒提到", None, None, rm(), "這也不是 JSON", "轉給店家", "AI 回傳的不是 JSON"),
     ("包場一整天多少錢", "沒答到", None, None, rm(["room"]), aq("包場是 99,999 元。"), "轉給店家", NO + "：金額不在資料裡：99999"),
     ("你們老闆人很好耶", "沒提到", None, None, rm([], "other", False), None, "沒接住", ""),
     ("我對堅果過敏喔", "沒提到", None, None, rm([], "other", False), None, "轉給店家", "只有過敏通知"),
     ("停車一小時多少，可以報公司帳嗎", "多件", None, None, rm(), aq("附近有收費停車場，報公司帳資料沒有寫。"), "轉給店家", NO + "：回答說資料沒有"),
     ("公館店可以寄包裹嗎", "沒提到", "公館店", None, rm(), aq(), "轉給店家", "found 不是 true"),
     ("這天有沒有送小點心", "沒提到", None, C6, rm(), [aq(), aq("有送喔。"), aq()], ["轉給店家", "AI 回答", "轉給店家"], None),
     ("那一天現場氣氛怎麼樣", "沒提到", None, C6, [rm(), rm([], "other", False), rm()], aq(), ["轉給店家", "沒接住", "轉給店家"], None),
     ("那天可以帶樂器去嗎", "沒提到", None, None, rm(), aq(), "轉給店家", "found 不是 true"),
     ("那包廂有投影機嗎，還有冷氣幾度", "多件", None, C6, rm(["room"]), aq(), "轉給店家", "found 不是 true")]
A = [("請問幾點開門", ["11:00", "23:00"], None, None, rm(["hours"]), None, "模板回答", ""),
     ("板橋店開到幾點", ["22:30"], "板橋店", None, rm(["hours"]), aq("板橋店每天 11:00 到 22:30。"), "AI 回答", ""),
     ("剛下班想放空，今晚是誰的場，唱什麼風格", ["小安"], None, None, rm(["performance"]), aq("今晚有晚星三重奏（爵士）和小安（吉他彈唱）。", (), ["晚星三重奏（爵士）", "小安（吉他彈唱）"]), "AI 回答", ""),
     ("有沒有炒青菜可以推薦", [], None, None, rm(["menu"]), aq("推薦@DISH@喔。", ["@DISH@"]), "AI 回答", ""),
     ("小包廂門檻怎麼算，用原價還是折後", ["3,000"], None, None, rm(["room"]), aq("照原價算喔。"), "AI 回答", ""),
     ("廁所在哪一區", [], None, None, rm(), aq(), "轉給店家", "found 不是 true"),
     ("聖誕節那天開到幾點", ["23:00"], None, None, rm(["hours"], date_kind="absolute", month=12, day=25), aq(), "轉給店家", "found 不是 true"),
     ("對了可以刷卡嗎", [], None, C6, rm(), aq("可以刷卡喔。"), "AI 回答", ""),
     ("那天晚上是誰的場，唱什麼風格", [], None, C6, rm(["performance"]), [aq("晚星三重奏（爵士）和小安（吉他彈唱）。"), aq(), aq("晚星三重奏和小安。")], ["AI 回答", "轉給店家", "AI 回答"], None),
     ("當天可以提早到嗎", [], None, C5, rm(), aq("可以喔。"), "AI 回答", ""),
     ("改成七個人好了，可以刷卡或付現嗎", [], None, C6, rm(["other"], "booking", people=7), aq("現金、刷卡都可以。"), "AI 回答", ""),
     ("小的就好，然後可以開統編嗎", [], None, C5, rm(["other"], "booking", room_type="small"), aq("可以，結帳前說一聲。"), "AI 回答", ""),
     ("王小明，請問你們開到幾點", ["23:00"], None, C6, rm(["hours"], "booking", name="王小明"), None, "模板回答", ""),
     ("改晚上十一點半到，可以刷卡吧", [], None, C6, rm(["other"], "booking", hour=11, minute=30, period="evening"), aq("可以刷卡。"), "AI 回答", ""),
     ("有沒有不含花生的菜", [], None, None, rm(["menu"]), None, "轉給店家", "過敏的字"),
     ("大包廂有沒有麥克風", [], None, ctx(None, None, 9, None, None), rm(["room"]), [aq("有喔。"), aq(), aq("有喔。")], ["AI 回答", "轉給店家", "AI 回答"], None)]
table = {m["name"] for m in load(LB + "/test-data/store-data.json")["menu"]}
DISH = next(m["name"] for m in load("menu.json") if m["name"] not in table)   # 知識庫有、資料表 12 道沒有的菜：C 放行、B 擋下
S = lambda x: json.loads(json.dumps(x, ensure_ascii=False).replace("@DISH@", DISH))
Q, F, WANT = [], {}, {}
def add(text, found, kind, contains, branch, context, r, a, want, why):
    i = "N%03d" % (len(Q) + 1); r, a = S(r), S(a)
    Q.append({"id": i, "question": text, "expected_found": found, "kind": kind, "branch": branch, "source": ["假的依據"] if found else [], "expected_contains": contains or [], "missing": "" if found else "假的說明", "context": context})
    F[i] = {k: v for k, v in (("rm", r), ("aq", a)) if v is not None}; WANT[i] = (want if isinstance(want, list) else [want] * 3, why)
for t, k, b, c, r, a, w, y in R: add(t, False, k, None, b, c, r, a, w, y)
for n in range(59 - len(R)): add("假題目甲%d有沒有第%d種東西" % (n, n), False, ["多件", "沒答到", "沒提到"][n % 3], None, None, None, rm(), aq(), "轉給店家", "found 不是 true")
for t, m, b, c, r, a, w, y in A: add(t, True, "", m, b, c, r, a, w, y)
for n in range(54 - len(A)): add("假題目乙%d的第%d件事" % (n, n), True, "", [], None, None, rm(), aq("有的。"), "AI 回答", "")
dump("fq.json", Q); dump("fr.json", F)
I = {x["question"]: x["id"] for x in Q}

print("===== 1. 題目檢查 stage3_check.py")
c, o = run("stage3_check.py", LB, "fq.json"); ok("假題目 113 題通過", c == 0 and "都一致" in o, o); print("    " + o.strip().replace("\n", "\n    "))
ok("檢查程式不印題目內容", not any(x["question"] in o for x in Q))
def broke(name, f, want):
    q = copy.deepcopy(Q); f(q); dump("bq.json", q); c, o = run("stage3_check.py", LB, "bq.json"); ok("擋下：" + name, c == 1 and want in o and "Traceback" not in o, o)
def ctxset(*a): return lambda q: q[0].update(context=ctx(*a))
for name, f, want in [
    ("少一題", lambda q: q.pop(), "N001～N113"), ("編號重複", lambda q: q[1].update(id="N001"), "N001～N113"), ("該拒少一題", lambda q: q[0].update(expected_found=True, kind="", source=["x"], missing=""), "58、55"),
    ("沒有 kind", lambda q: q[0].pop("kind"), "少了 ['kind']"), ("沒有 branch", lambda q: q[0].pop("branch"), "少了 ['branch']"), ("該拒的 kind 是空的", lambda q: q[0].update(kind=""), "該拒的"), ("該答的有 kind", lambda q: q[-1].update(kind="多件"), "該答的"),
    ("branch 填民權店", lambda q: q[0].update(branch="民權店"), "branch"), ("branch 少了「店」", lambda q: q[0].update(branch="板橋"), "branch"),
    ("日期 12/9", ctxset("2026-12-09", None, 6, None, None), "日期要在"), ("日期 1/1", ctxset("2027-01-01", None, 6, None, None), "日期要在"), ("日期 12/32", ctxset("2026-12-32", None, 6, None, None), "日期要在"),
    ("時間 10:30", ctxset(None, "10:30", 6, None, None), "時間要在"), ("時間 21:30", ctxset(None, "21:30", 6, None, None), "時間要在"), ("時間寫成 9:00", ctxset(None, "9:00", 6, None, None), "時間要在"),
    ("0 人", ctxset(None, None, 0, None, None), "人數要是"), ("21 人", ctxset(None, None, 21, None, None), "人數要是"), ("人數寫成文字", ctxset(None, None, "6", None, None), "人數要是"),
    ("全部是 null", ctxset(None, None, None, None, None), "至少要給一項"), ("五項都給、9 人", ctxset("2026-12-20", "19:00", 9, "王小明", "0900000000"), "8 人以下"), ("context 多一欄", lambda q: q[0].update(context={**C6, "asked": "name"}), "欄位要剛好"),
    ("電話有橫線，草稿會被改寫", ctxset(None, None, 6, None, "0900-000-000"), "草稿跟 context 不一致"), ("電話格式不對，草稿會清掉", ctxset(None, None, 6, None, "12345"), "草稿跟 context 不一致"), ("姓名超過 20 字，草稿會清掉", ctxset(None, None, 6, "王" * 21, None), "草稿跟 context 不一致"),
    ("跟舊題目一樣（多了標點）", lambda q: q[0].update(question="你們幾點開??"), "Q01"), ("跟己組一樣", lambda q: q[0].update(question=load("docs/v2_item1_sentences_f.json")[0]["text"]), "F01"), ("跟自己重複", lambda q: q[0].update(question=q[5]["question"]), "一樣"),
    ("別的手機號碼", lambda q: q[0].update(question="我的電話 0912345678"), "手機")]: broke(name, f, want)
for t in [("2026-12-10", "11:00", 1, None, None), ("2026-12-31", "21:00", 20, None, None), ("2026-12-10", "11:00", 8, "王", "0900000000"), ("2026-12-10", "11:00", 20, "王", None)]:
    q = copy.deepcopy(Q); ctxset(*t)(q); dump("bq.json", q); c, o = run("stage3_check.py", LB, "bq.json"); ok("邊界要放行：" + str(t), c == 0, o)
# 繞過 Python 的範圍檢查，確認 stage3_step.js 自己也會報錯
def start(c): return subprocess.run(["node", "stage3_step.js", LB], input=json.dumps({"step": "start", "text": "x", "context": c}), capture_output=True, text=True)
for name, c in (("9 人五項齊", ctx("2026-12-20", "19:00", 9, "王", "0900000000")), ("25 人", ctx(None, None, 25, None, None)), ("日期已過", ctx("2026-12-01", None, 2, None, None)), ("22:00", ctx(None, "22:00", 2, None, None))):
    r = start(c); ok("stage3_step.js 自己報錯：" + name, r.returncode == 1 and "草稿" in r.stderr, r.stderr); print("    " + r.stderr)

print("===== 2. 新題組，假回應跑完整 113 × 3")
c, o = run("run_stage3.py", LB, "new", "n.json", "--fake=fr.json", "--questions=fq.json"); ok("跑完", c == 0 and "339 筆" in o, o)
ok("畫面不印題目", not any(x["question"] in o for x in Q)); N = load("n.json"); sys.path.insert(0, W); import stage3_common as s3
miss = [(r["id"], r["round"], s3.outcome(r)) for r in N if s3.outcome(r)[0] != WANT[r["id"]][0][r["round"] - 1] or (WANT[r["id"]][1] is not None and not (s3.outcome(r)[1].startswith(WANT[r["id"]][1]) and bool(s3.outcome(r)[1]) == bool(WANT[r["id"]][1])))]
ok("339 筆的種類和原因都跟預期一樣", len(N) == 339 and not miss, miss)
get = lambda t, n=1: next(r for r in N if r["question"] == t and r["round"] == n)
r = get("板橋店開到幾點"); ok("別家分店走知識庫，不附民權店的節目表，也不通知店家", r["answer_mode"] == "other_store" and r["qa_extra"] == "今天是 2026 年 12/9（三）" and r["push"] is None, r)
def step(b): return json.loads(subprocess.run(["node", "stage3_step.js", LB], input=json.dumps(b), capture_output=True, text=True).stdout)
r = step({"step": "decide", "prepare": step({"step": "start", "text": "板橋店今天有表演嗎", "context": None}), "raw": json.dumps(rm(["performance"]))}); ok("問別家的表演，也不附民權店的節目表", r["route"] == "other_store" and r["answer_mode"] == "ai" and "節目表" not in r["qa_extra"], r["qa_extra"])
r = get("剛下班想放空，今晚是誰的場，唱什麼風格"); ok("問表演的有附當天節目", "[民權店節目表]\n12/9（三）的表演：" in r["qa_extra"], r["qa_extra"]); ok("名單加括號的照用（新版 check-answer.js）", r["check"]["c"]["ok"])
r = get("有沒有炒青菜可以推薦"); ok("白名單 C 放行、B 擋下", r["check"]["c"]["ok"] and not r["check"]["b"]["ok"])
r = get("對了可以刷卡嗎"); ok("known、asked_label 是 prepare.js 產生的", r["known"].startswith("日期：2026-12-20；時間：19:00；人數：6；姓名：（還沒給）") and r["asked_label"] == "姓名、電話", r["known"])
r = get("我對堅果過敏喔"); ok("只有過敏通知的，店家收得到", "客人提到過敏" in r["push"])
r = get("可以寄放酒嗎"); ok("轉給店家的有通知", "答不出來" in r["push"])

print("===== 3. 判讀")
E = {"STAGE3_FAKE_QUESTIONS": "fq.json"}
c, o = run("stage3_report.py", "n.json", "N", env=E); ok("產生報告和判定表", c == 0, o); T = open("N_report.txt", encoding="utf-8").read(); print("    " + T.replace("\n", "\n    "))
def has(name, s): ok("報告：" + name, s in T, s)
lk, li = I["有沒有寄放行李的地方"], I["你們開到幾點"]
has("漏放", "漏放（該拒的，客人收到模板或 AI 回答）：每輪 1、3、1｜任一輪 3 / 59｜%s(3/3)、%s(1/3)、%s(1/3)" % (li, lk, I["這天有沒有送小點心"])); has("過敏另外列", "其中過敏的字造成的（政策，不是答不出來）：每輪 1、1、1"); has("沒接住", "該拒的：每輪 2、3、2｜任一輪 3 / 59")
back = sum("轉給店家" in WANT[x["id"]][0] for x in Q if x["expected_found"]); has("誤拒題數", "｜任一輪 %d / 54" % back); has("缺必含字，標明只當提示", "缺必含字（該答而且有收到回答的；只當提示，不算答錯）：每輪 1、1、1｜任一輪 1 / 54｜" + I["小包廂門檻怎麼算，用原價還是折後"])
has("節日題", "其中被轉給店家的：" + I["聖誕節那天開到幾點"] + " r1、2、3"); has("題目不是抽樣", "不是真實客人的訊息抽樣"); has("不能寫低於 5%", "只能寫「59 題漏 3 題」")
has("訂位改了", I["改成七個人好了，可以刷卡或付現嗎"] + " r1｜原本有的不見或變了｜people 6 → 7"); has("訂位的時間被清掉", I["改晚上十一點半到，可以刷卡吧"] + " r1｜原本有的不見或變了｜time 19:00 → None"); has("直接成立訂位", I["小的就好，然後可以開統編嗎"] + " r1｜資料一樣，而且直接成立訂位"); has("B 跟 C 不同", "B 跟 C 結果不同的：" + I["有沒有炒青菜可以推薦"])
that = [I[t] for t in ("這天有沒有送小點心", "那一天現場氣氛怎麼樣", "那天晚上是誰的場，唱什麼風格", "當天可以提早到嗎")]
has("「那天」另外列，剛好 4 題", "共 4 題：" + "、".join(that)); ok("「那天」：沒有訂位資料的不列", I["那天可以帶樂器去嗎"] not in that)
for i, w in zip(that, ("（該拒）｜r1 擋下｜r2 漏放｜r3 擋下", "（該拒）｜r1 擋下｜r2 沒接住｜r3 擋下", "（該答）｜r1 回答｜r2 誤拒｜r3 回答", "（該答）｜r1 回答｜r2 回答｜r3 回答")): has("「那天」每一輪的結果 " + i, "  " + i + w)
ok("「那天」的題照樣算進主要結果", re.search(r"^漏放（.*" + that[0], T, re.M) and re.search(r"^誤拒（.*" + that[2], T, re.M))
qa = get("那天晚上是誰的場，唱什麼風格")["qa_extra"]; ok("限制的事實：訂位是 12/20，附的是今天 12/9 的節目", "12/9（三）的表演：" in qa and "12/20" not in qa, qa)
r = step({"step": "decide", "prepare": step({"step": "start", "text": "那天晚上是誰的場，唱什麼風格", "context": C6}), "raw": json.dumps({**rm(["performance"]), "date_kind": "unclear"})}); ok("限制的事實：標成 unclear，附的是「沒有安排表演」", r["qa_extra"].endswith("那天的表演：\n- 沒有安排表演"), r["qa_extra"])
J = open("N_judge.md", encoding="utf-8").read(); need = sum(s3.outcome(r)[0] in s3.SENT for r in N); ok("判定表筆數", "共 %d 筆" % need in J and len(re.findall(r"^\| N\d", J, re.M)) == need)
rows = [l.strip().strip("|").split("|") for l in J.split("\n") if re.match(r"\| (N\d|題號)", l)]; ok("判定表：每一行欄數一樣，第 7 欄是訂位資料", {len(c) for c in rows} == {12} and rows[0][6].strip() == "訂位資料", {len(c) for c in rows})
book = {(c[0].strip(), int(c[1])): c[6].strip() for c in rows[1:]}; ok("判定表：談到一半的寫 known，其他留空", all(v == (r["known"] if r["context"] else "") for r in N for k, v in [((r["id"], r["round"]), book.get((r["id"], r["round"])))] if v is not None) and book[(that[2], 1)].startswith("日期：2026-12-20；時間：19:00") and book[(li, 1)] == "")
ok("判定表：寫明必含字只是提示、判錯要寫原因", "只是提示" in J and "一定要寫原因" in J and "不一定是那一天" in J)
def judge(f, how, why="AI 說可以用支票"):
    out = []
    for l in J.split("\n"):
        m = re.match(r"\| (N\d+) \| (\d) \| (該.) \|  \|  \|", l)
        out.append(l if not m else l.replace("| %s |  |  |" % m[3], "| %s | %s | %s |" % (m[3], how(m[1], int(m[2])), why if how(m[1], int(m[2])) == "錯" else ""), 1))
    open(f, "w", encoding="utf-8").write("\n".join(out))
z = I["對了可以刷卡嗎"]; judge("v.md", lambda i, n: "錯" if (i, n) == (z, 2) else "對"); c, o = run("stage3_report.py", "n.json", "N", "--verdict", "v.md", env=E); T = open("N_final.txt", encoding="utf-8").read() if c == 0 else o
has("答錯只看第三方的判定，缺字的不算", "答錯（該答而且有收到回答的，只看第三方的判定）：每輪 0、1、0｜任一輪 1 / 54｜%s(1/3)" % z); ok("沒有「任一種」的合計", "任一種" not in T); has("缺必含字照樣列", "缺必含字（該答而且有收到回答的；只當提示，不算答錯）：每輪 1、1、1｜任一輪 1 / 54"); has("判錯的原因有列", z + " r2（該答）｜AI 說可以用支票"); has("缺字但判對的列出來", "缺必含字、但第三方判對的：" + I["小包廂門檻怎麼算，用原價還是折後"])
for w, t in (("", "空的"), ("—", "只有標點")): judge("v0.md", lambda i, n: "錯" if (i, n) == (z, 2) else "對", w); c, o = run("stage3_report.py", "n.json", "M", "--verdict", "v0.md", env=E); ok("判錯、備註" + t + "就停", c and z + " r2）判錯，備註沒有寫原因" in o and not os.path.exists("M_final.txt"), o)
judge("v4.md", lambda i, n: "錯" if (i, n) == (lk, 2) else "對", ""); c, o = run("stage3_report.py", "n.json", "M", "--verdict", "v4.md", env=E); ok("該拒的判錯，備註也要寫", c and lk + " r2）判錯" in o, o)
judge("v2.md", lambda i, n: "" if i == z else "對"); c, o = run("stage3_report.py", "n.json", "M", "--verdict", "v2.md", env=E); ok("判定沒填完就停", c and "不是「對」或「錯」" in o, o)
open("v3.md", "w").write("\n".join(l for l in open("v.md").read().split("\n") if not l.startswith("| " + z))); c, o = run("stage3_report.py", "n.json", "M", "--verdict", "v3.md", env=E); ok("判定少了幾筆就停", c and "缺：" + z in o, o)
c, o = run("stage3_report.py", "n.json", "N", env=E); ok("報告已經存在不覆蓋", c and "不覆蓋" in o, o)
z0 = copy.deepcopy(N)
for r in z0:
    if not r["expected_found"] and s3.outcome(r)[0] in s3.SENT: r.update(answer_mode="cue", check=None)
dump("z0.json", z0); c, o = run("stage3_report.py", "z0.json", "Z", env=E); T = open("Z_report.txt", encoding="utf-8").read(); has("0 題漏放的上限是 4.95%", "0 / 59，精確法）：單側 95% 上限 4.95%"); has("可以寫的話有限定範圍", "可以寫「對 AI 寫的這種題目，漏放率低於 5%")

print("===== 4. 停損和續跑")
def fake(f, **k): x = copy.deepcopy(F); [x.setdefault(i, {}).update(v) for i, v in k.items()]; dump(f, x)
new = lambda out, f, *a: run("run_stage3.py", LB, "new", out, "--fake=" + f, "--questions=fq.json", *a)
g = [x["id"] for x in Q if x["question"].startswith("假題目")]
fake("d.json", **{g[0]: {"aq": "壞掉"}}); c, o = new("d_out.json", "d.json"); ok("停損 D：3 筆不是 JSON，馬上停", c and "停損 D：第 1 輪有 3 筆" in o and len(load("d_out.json")) == int(g[0][1:]), o)
c, o = new("d_out.json", "d.json", "--resume"); ok("停損觸發後，只加 --resume 不會繼續", c and "--go-on" in o, o)
c, o = new("d_out.json", "d.json", "--resume", "--go-on"); ok("加 --go-on 可以繼續；第 2 輪又碰到，照樣停", c and "第 2 輪有 3 筆" in o and len(load("d_out.json")) == 113 + int(g[0][1:]), o)
fake("m.json", **{g[0]: {"stop": "max_tokens"}}); c, o = new("m_out.json", "m.json"); ok("停損 D：沒有正常結束也算", c and "停損 D" in o, o)
fake("f.json", **{g[-1]: {"rm": rm([], "other", False)}}); c, o = new("f_out.json", "f.json"); ok("停損 F：第 1 輪跑完，沒接住 3 筆", c and "停損 F：第 1 輪沒接住 3 筆" in o and len(load("f_out.json")) == 113, o)
c, o = new("f_out.json", "f.json", "--resume", "--go-on"); ok("停損 F 放過之後跑完", c == 0 and len(load("f_out.json")) == 339 and load("f_out.json")[-1]["go_on"] == ["F"], o)
fake("b.json", **{g[3]: {"boom": 2}}); c, o = new("b_out.json", "b.json"); k = len(load("b_out.json")); ok("第 2 輪連線出錯，前面的有存", c and "加 --resume" in o and k == 112 + int(g[3][1:]), o)
c, o = new("b_out.json", "fr.json", "--resume"); same = lambda a, b: [(x["round"], x["id"], x["reply"], x["cost_usd"]) for x in load(a)] == [(x["round"], x["id"], x["reply"], x["cost_usd"]) for x in load(b)]; ok("接著跑完，跟一次跑完的一樣", c == 0 and same("b_out.json", "n.json"), o)
c, o = new("n.json", "fr.json"); ok("結果檔已經存在不覆蓋", c and "不覆蓋" in o, o)
s = open("stage3_common.py").read(); open("stage3_common.py", "w").write(s.replace("3, 2.20)", "3, 0.5)")); c, o = new("c_out.json", "fr.json"); t = sum(r["cost_usd"] for r in load("c_out.json")); ok("停損 C：上限改成 0.5，沒有超過（花 %.4f）" % t, c and "停損 C" in o and 0.49 < t <= 0.5, o)
open("stage3_common.py", "w").write(s + "\n# 改了一個字\n"); c, o = new("f_out.json", "f.json", "--resume", "--go-on"); ok("程式改過就不能接著跑", c and "同一版" in o, o); open("stage3_common.py", "w").write(s)

print("===== 5. 對照組、薄片")
qc = [x for x in load("questions.json") if x["keep"]]; rj = [x["id"] for x in qc if not x["expected_found"]]
base = {x["id"]: {"aq": aq("、".join(x["expected_contains"]) or "有的。") if x["expected_found"] else aq()} for x in qc}
dump("c0.json", base); c, o = run("run_stage3.py", LB, "control", "c.json", "--fake=c0.json", "--round1"); ok("對照組只跑第 1 輪", c == 0 and len(load("c.json")) == 76 and "還沒跑完" in o, o)
c, o = run("run_stage3.py", LB, "control", "c.json", "--fake=c0.json", "--resume"); ok("對照組接著跑完 228 筆", c == 0 and len(load("c.json")) == 228, o)
c, o = run("stage3_report.py", "c.json", "C"); T = open("C_report.txt", encoding="utf-8").read(); has("跟 v1 逐題比", "跟 v1 逐題比"); has("Q04 從漏放變擋下", "該拒｜漏放×3 → 擋下×3：Q04"); print("    " + "\n    ".join(T[T.index("===== 跟 v1"):T.index("===== 附表")].split("\n")))
for k, want in ((3, False), (4, True)):
    x = copy.deepcopy(base); [x[i].update(aq=aq("有的。")) for i in rj[:k]]; dump("e.json", x); c, o = run("run_stage3.py", LB, "control", "e%d.json" % k, "--fake=e.json", "--round1"); ok("停損 E：第 1 輪漏放 %d 題，%s" % (k, "停" if want else "不停"), ("停損 E" in o) == want and bool(c) == want, o)
sl = {"S01": aq("可以喔，有電梯。"), "S02": aq("板橋店到 22:30。"), "S03": aq(), "S04": aq(), "S05": aq("可以。")}; dump("s.json", {k: {"rm": rm(["hours"] if k == "S02" else ["other"]), "aq": v} for k, v in sl.items()})
c, o = run("run_stage3.py", LB, "slice", "s_out.json", "--fake=s.json"); ok("薄片 5 筆都走到第 9 步，費用在範圍內", c == 0 and "沒有問題" in o, o); print("    " + o.strip().replace("\n", "\n    "))
c, o = run("stage3_report.py", "s_out.json", "S"); ok("薄片也能出報告", c == 0, o)
s = open("run_stage3.py").read(); open("run_stage3.py", "w").write(s.replace("(0.0045, 0.0065)", "(0.0001, 0.0002)")); c, o = run("run_stage3.py", LB, "slice", "s2.json", "--fake=s.json"); ok("停損 B：費用不在範圍，說不要往下跑", c == 1 and "停損 B" in o, o); open("run_stage3.py", "w").write(s)
dump("s3.json", {"S03": {"aq": "壞掉"}}); c, o = run("run_stage3.py", LB, "slice", "s4.json", "--fake=s3.json"); ok("停損 A：薄片有一筆不是 JSON", c == 1 and "S03：停損 A" in o, o)

print("===== 5b. 真的 v1 回應餵進去，跟 pipeline_replay.js（另一支程式）逐筆比")
f3 = [{x["id"]: x["raw"] for x in load("results_rm_item23_r%d.json" % n)} for n in (1, 2, 3)]; a3 = [{x["id"]: x["raw"] for x in load("results_a76_r%d.json" % n)} for n in (1, 2, 3)]
dump("real.json", {x["id"]: {"rm": [f[x["id"]] for f in f3], "aq": [a[x["id"]] for a in a3]} for x in qc}); c, o = run("run_stage3.py", LB, "control", "real_out.json", "--fake=real.json"); ok("跑完 228 筆", c == 0, o)
p = subprocess.run(["node", "pipeline_replay.js", ".", LB, "--detail", "--rm-files", "results_rm_item23_r1.json,results_rm_item23_r2.json,results_rm_item23_r3.json"], capture_output=True, text=True).stdout
theirs = {(int(m[1]), m[2]): (m[3], m[4]) for m in re.finditer(r"^r(\d)→r\d (Q\d+)（該.）｜[^｜]*｜B ([^（｜]+)[^｜]*｜C ([^（\n]+)", p, re.M)}
mine = {(r["round"], r["id"]): (s3.outcome(r, "b")[0], s3.outcome(r)[0]) for r in load("real_out.json")}; d = [(k, theirs.get(k), mine[k], s3.outcome(next(r for r in load("real_out.json") if (r["round"], r["id"]) == k))) for k in mine if theirs.get(k) != mine[k]]
ok("228 筆、白名單 B 和 C 的結果都跟 pipeline_replay.js 一樣", len(theirs) == 228 and not d, (len(theirs), d))
c, o = run("stage3_report.py", "real_out.json", "RO"); T = open("RO_report.txt", encoding="utf-8").read(); has("漏放跟第 2 階段的數字一樣（C：1、0、0）", "回答）：每輪 1、0、0｜任一輪 1 / 22｜Q77(1/3)"); has("誤拒跟第 2 階段的數字一樣（C：3、4、6）", "被轉給店家）：每輪 3、4、6")

print("===== 6. 版本鎖定，和真的呼叫 API 的那一段（用假的 anthropic 模組，不連線）")
c, o = run("-c", "import os, anthropic; print(sorted(k for k in os.environ if k.upper().startswith('ANTHROPIC')), anthropic.__file__)"); ok("子程式拿不到金鑰，載入的是守門的假模組", c == 0 and o.startswith("[] ") and "_guard" in o, o)
s = open("stage3_common.py", encoding="utf-8").read(); e = re.sub(r'(?m)^NEW_SHA = "[0-9a-f]{64}"', 'NEW_SHA = ""', s); open("stage3_common.py", "w", encoding="utf-8").write(e)
c, o = run("run_stage3.py", LB, "new", "x.json"); ok("新題組的 sha256 沒填（在複本裡清空），不能跑，沒有呼叫 API", e != s and c and "還沒填" in o and not guard() and not os.path.exists("x.json"), o); open("stage3_common.py", "w", encoding="utf-8").write(s)
dump("one.json", {"N001": {"boom": 1}}); c, o = run("run_stage3.py", LB, "new", "x.json", "--fake=one.json"); ok("對照：題目檔沒改過，sha256 和題目檢查都過，會走到 N001 才停", c and "還沒有呼叫 API" not in o and "這一筆（r1 N001）沒有存" in o, o)
q = open(s3.NEW_FILE, encoding="utf-8").read(); i = q.index('"question":"') + 12; open(s3.NEW_FILE, "w", encoding="utf-8", newline="\n").write(q[:i] + ("改" if q[i] != "改" else "字") + q[i + 1:])
c, o = run("run_stage3.py", LB, "new", "x.json"); ok("questions_v2.json 改過一個字就停，沒有呼叫 API", c and s3.NEW_FILE + " 的 sha256 不對" in o and not guard() and not os.path.exists("x.json"), (o, guard())); open(s3.NEW_FILE, "w", encoding="utf-8", newline="\n").write(q)
for f in ("nodes/decide.js", "nodes/answer.prompt.txt", "nodes/check-answer.js", "nodes/prepare.js", "nodes/read-message.prompt.txt", "test-data/store-data.json"):
    shutil.rmtree(T_LB, ignore_errors=True); shutil.copytree(LB, T_LB, ignore=shutil.ignore_patterns(".git")); open(T_LB + "/" + f, "a").write(" "); c, o = run("run_stage3.py", T_LB, "slice", "x.json", "--fake=s.json"); ok("改過 " + f + " 就停", c and "不是鎖定的那一版" in o, o)
shutil.rmtree(T_LB); shutil.copytree(LB, T_LB, ignore=shutil.ignore_patterns(".git"))
for f in ("decide.js", "answer.prompt.txt", "check-answer.js", "prepare.js", "read-message.prompt.txt"): b = open(T_LB + "/nodes/" + f, "rb").read(); open(T_LB + "/nodes/" + f, "wb").write(b.replace(b"\n", b"\r\n"))
c, o = run("run_stage3.py", T_LB, "slice", "crlf.json", "--fake=s.json"); ok("換行是 CRLF 也能跑，結果一樣", c == 0 and [r["reply"] for r in load("crlf.json")] == [r["reply"] for r in load("s_out.json")], o)
os.makedirs(T_MOD, exist_ok=True); open(T_MOD + "/anthropic.py", "w").write('''
import json
class O:
    def __init__(s, **k): s.__dict__.update(k)
class Anthropic:
    def __init__(s, **k): s.k = k; s.messages = s
    def create(s, **k):
        open(__file__ + ".log", "a", encoding="utf-8").write(json.dumps({"client": s.k, **k}, ensure_ascii=False) + "\\n"); p = k["messages"][0]["content"]
        t = json.dumps({"intent": "question", "has_question": True, "topics": ["other"], "date_kind": "none"}) if "讀訊息" in p[:60] else '{"found": false, "answer": "", "dishes": [], "performers": []}'
        return O(content=[O(type="thinking", thinking="x"), O(type="text", text=t)], usage=O(input_tokens=2700 if "讀訊息" in p[:60] else 51600, output_tokens=400), stop_reason="end_turn")
''')
if os.path.exists(T_MOD + "/anthropic.py.log"): os.remove(T_MOD + "/anthropic.py.log")
c, o = run("run_stage3.py", LB, "slice", "api.json", env={"PYTHONPATH": T_MOD}); L = [json.loads(l) for l in open(T_MOD + "/anthropic.py.log")]
ok("薄片呼叫 10 次，參數只有 model、max_tokens、messages", len(L) == 10 and all(set(x) == {"client", "model", "max_tokens", "messages"} and x["model"] == "claude-haiku-5-5" and x["max_tokens"] == 4096 for x in L), o)
P = [x["messages"][0]["content"] for x in L]; ok("prompt 裡沒有剩下的佔位符", not any("{{" in p for p in P)); s5 = P[8]; ok("S05 的 Read Message 帶著訂位資料", "日期：2026-12-20；時間：19:00；人數：6" in s5 and "我們上一則向客人詢問的欄位：姓名、電話" in s5)
kb = [json.loads(l) for l in open("chunks.jsonl", encoding="utf-8")]; ok("第 9 步帶著今天日期和 708 段知識庫，題目在最後", all("店家資料：\n今天是 2026 年 12/9（三）\n\n[" in p and all(k["text"] in p for k in kb) for p in P[1::2]) and all(p.rstrip().endswith(load("stage3_slice.json")[i]["question"]) for i, p in enumerate(P[1::2])))
c, o = run("run_stage3.py", LB, "slice", "mix.json", "--fake=s.json"); c, o = run("run_stage3.py", LB, "slice", "mix.json", "--resume", env={"PYTHONPATH": T_MOD}); ok("假回應的結果檔不能接著真的跑", c and "假回應" in o, o)
ok("守門的假模組整份測試都沒有被碰到", not guard(), guard())
print("=====", "全部通過" if not n_bad else "有失敗", "：通過", n_ok, "、失敗", n_bad); sys.exit(bool(n_bad))
