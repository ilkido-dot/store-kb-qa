# v2 第 1 項的第二次付費測試：己組 25 句 × 3 輪，戊組 40 句、加測 2 句各 1 輪（回歸測試）。會呼叫 API、會花錢
# 走的是現在 n8n 的流程和示範資料：Read Message → decide.js → 走 AI 的才呼叫 Answer Question → check-answer.js。不經過 n8n
# 跟第一次（run_item1_paid.py）不同：給 AI 的資料多了今天的日期，answer.prompt.txt 多了第 7 條；多了己組；每一組的輪數不同
# 用法（在 item1_paid2 資料夾，先設好環境變數 ANTHROPIC_API_KEY）：
#   py run_item1_paid2.py <lb 資料夾> <結果檔> --slice    先跑薄片：加測的 2 句 × 1 輪
#   py run_item1_paid2.py <lb 資料夾> <結果檔>            全部：25 × 3 ＋ 42 × 1 ＝ 117 筆
#   加 --resume：中途斷掉時，接著同一個結果檔跑，跑過的不重跑（花費上限連前面的一起算）
#   加 --fake：用假回應，不呼叫 API、不用金鑰（測程式用）
# 花費到 CAP 就停。每一句跑完就存檔；結果檔已經存在、又沒加 --resume，就不跑，不覆蓋。
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime

MODEL = "claude-haiku-5-5"
# 單價（每 token，美元）：Haiku 5.5、prompt 10 萬 token 以內（lb 的 test-results/v8.md，2026-12-28 對照過官方價目頁）
PRICE_IN = 0.10 / 1000000
PRICE_OUT = 0.50 / 1000000
CAP = 0.12
# 三個檔都要是定稿的那一版（換行換成 LF 之後的 sha256）
WANT = {"decide.js": "ead788408f5fb5752c5f534cc95b54df1405e3c718bc794867abff50adefa793",
        "answer.prompt.txt": "bce752daa6054f2ebda1e108fdc0dd5937c21c057f893952dd7c2f1e5ff437f5",
        "read-message.prompt.txt": "6b584a9278f666c7007425de3d9fea92384fdd3950be1d60f838c57c6fcc3cc1"}
F_SHA = "392c4d0c4d7eb54cdf572514d248bfef47e95bedbd67cf69d5d366d048651450"   # 第三方記的 sha256；沒填就不跑
# 組名、句子檔、sha256、跑幾輪
SETS = [("己組", "docs/v2_item1_sentences_f.json", F_SHA, 3),
        ("戊組", "docs/v2_item1_sentences_e.json", "78c505f7bdffc75186f918462606961bec822ee8ba3899468552a90c1aa7d9df", 1),
        ("加測", "docs/v2_item1_sentences_x.json", "6240a0acf12ebcb956513d256de16781909eca4144db921b13eb130af9ee9c3a", 1)]
LABELS = {"己組": ("該轉", "該答"), "戊組": ("套得上", "套不上"), "加測": ("套不上",)}


def group(name, x):
    # 己組檔不改，由程式分組：「該轉」＝節日；「該答」＋performance＝表演；「該答」＋hours＝一般日期
    if name != "己組":
        return x["label"]
    if x["label"] == "該轉":
        return "節日"
    return {"performance": "表演", "hours": "一般日期"}[x["topic"]]



sys.stdout.reconfigure(errors="replace")   # Windows 主控台印不出來的字用 ? 代替，不要讓程式停掉

args = [a for a in sys.argv[1:] if not a.startswith("--")]
flags = [a for a in sys.argv[1:] if a.startswith("--")]
if len(args) != 2 or [f for f in flags if f not in ("--slice", "--fake", "--resume")]:
    sys.exit("用法：py run_item1_paid2.py <lb 資料夾> <結果檔> [--slice] [--resume] [--fake]")
LB, OUT = args
FAKE = "--fake" in flags
RESUME = "--resume" in flags
if os.path.exists(OUT) and not RESUME:
    sys.exit(OUT + " 已經存在，不覆蓋，停止")
if RESUME and not os.path.exists(OUT):
    sys.exit("找不到要接著跑的 " + OUT + "，停止")
NODE = shutil.which("node")
if not NODE:
    sys.exit("找不到 node，還沒有呼叫 API，停止")


def sha256_lf(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read().replace(b"\r\n", b"\n")).hexdigest()


def read(path):
    with open(path, encoding="utf-8") as f:   # 文字模式，CRLF 會變成 LF
        return f.read()


for name, want in WANT.items():
    got = sha256_lf(os.path.join(LB, "nodes", name))
    if got != want:
        sys.exit(name + " 不是定稿的那一版（" + got[:8] + "，應該是 " + want[:8] + "），停止")
RM = read(os.path.join(LB, "nodes", "read-message.prompt.txt"))
AQ = read(os.path.join(LB, "nodes", "answer.prompt.txt"))
for name, tpl, marks in (("read-message.prompt.txt", RM, ["known", "asked_label", "booked_label", "text"]), ("answer.prompt.txt", AQ, ["qa_data", "text"])):
    for m in marks:
        if "{{ $json." + m + " }}" not in tpl:
            sys.exit(name + " 裡找不到佔位符 " + m + "，停止")

todo = []
for name, path, want, n in SETS:
    if "--slice" in flags and name != "加測":
        continue
    if not want:
        sys.exit(name + "的 sha256 還沒填，停止")
    if not os.path.isfile(path):
        sys.exit("找不到 " + path + "，停止")
    if sha256_lf(path) != want:
        sys.exit(path + " 的 sha256 不對，停止")
    rows = json.loads(read(path))
    bad = [str(x.get("id")) for x in rows if not x.get("id") or not x.get("text") or x.get("label") not in LABELS[name] or x.get("topic") not in ("hours", "room", "performance") or (name == "己組" and x.get("topic") == "room")]
    if bad or len({x["id"] for x in rows}) != len(rows):
        sys.exit(path + " 的欄位不對，或編號重複，停止：" + "、".join(bad))
    print(name, path, len(rows), "句 ×", n, "輪，sha256（LF）", want)
    if name == "己組":
        n_group = {g: sum(group(name, x) == g for x in rows) for g in ("節日", "表演", "一般日期")}
        print("  分組：" + "、".join(g + " " + str(c) + " 句" for g, c in n_group.items()))
    todo += [(name, x, rnd) for rnd in range(1, n + 1) for x in rows]
todo.sort(key=lambda t: t[2])   # 先把每一組的第 1 輪跑完，再跑己組的第 2、3 輪
if len({x["id"] for _, x, _ in todo}) != len({(name, x["id"]) for name, x, _ in todo}):
    sys.exit("不同組的編號重複，停止")
print("要跑", len(todo), "筆｜花費上限 US$", CAP, "｜假回應" if FAKE else "")

if FAKE:
    def call(prompt, text, which):
        # 假回應：主題用句子檔標的那一個；AI 輪流回「有答案」「沒答案」「不是 JSON」「自己編優惠」，四種都要走得通
        global fake_n
        if which == "rm":
            t = next(x["topic"] for _, x, _ in todo if x["text"] == text)
            return "```json\n" + json.dumps({"intent": "question", "has_question": True, "topics": [t], "date_kind": "none"}) + "\n```", 2700, 300, "end_turn"
        fake_n += 1
        return ['{"found": true, "answer": "每天 11:00 到 23:00。", "dishes": [], "performers": []}', '{"found": false, "answer": "", "dishes": [], "performers": []}',
                "這不是 JSON", '{"found": true, "answer": "今天免費招待。", "dishes": [], "performers": []}'][fake_n % 4], 1030, 190, "end_turn"
    fake_n = -1
else:
    import anthropic
    client = anthropic.Anthropic()

    def call(prompt, text, which):
        r = client.messages.create(model=MODEL, max_tokens=4096, messages=[{"role": "user", "content": prompt}])   # temperature、thinking 不設定，跟 n8n 一樣
        return "".join(b.text for b in r.content if b.type == "text"), r.usage.input_tokens, r.usage.output_tokens, r.stop_reason


def step(body):
    r = subprocess.run([NODE, "item1_step.js", LB], input=json.dumps(body, ensure_ascii=False), capture_output=True, text=True, encoding="utf-8")
    if r.returncode != 0:
        sys.exit("item1_step.js 出錯，停止：" + r.stderr[-500:])
    return json.loads(r.stdout)


def fill(tpl, values):
    for k, v in values.items():
        tpl = tpl.replace("{{ $json." + k + " }}", v)
    return tpl


results, total = [], 0.0
if RESUME:
    results = json.loads(read(OUT))
    if any(r["fake"] != FAKE or r["sha256"] != WANT for r in results):
        sys.exit("結果檔裡混了假回應，或不是同一版程式和 prompt，不能接著跑，停止")
    total = sum(r["cost_usd"] for r in results)
    print("接著跑：已經有", len(results), "筆，花了 US$", round(total, 6))
done = {(r["round"], r["id"]) for r in results}
for name, x, rnd in todo:
    if (rnd, x["id"]) in done:
        continue
    if total >= CAP:
        sys.exit("花費到上限 US$ " + str(CAP) + "，停止。已經存了 " + str(len(results)) + " 筆")
    started = datetime.now().astimezone().isoformat(timespec="seconds")
    t0 = time.perf_counter()
    calls = []
    raw, i, o, stop = call(fill(RM, {"known": "（還沒有任何資料）", "asked_label": "（沒有）", "booked_label": "（沒有）", "text": x["text"]}), x["text"], "rm")
    calls.append({"step": "Read Message", "raw": raw, "input_tokens": i, "output_tokens": o, "stop_reason": stop})
    d = step({"step": "decide", "text": x["text"], "raw": raw})
    reply, push, problems = d["reply"], d["push"], None
    if d["answer_mode"] == "ai":
        raw2, i, o, stop = call(fill(AQ, {"qa_data": d["qa_data"], "text": x["text"]}), x["text"], "aq")
        calls.append({"step": "Answer Question", "raw": raw2, "input_tokens": i, "output_tokens": o, "stop_reason": stop})
        c = step({"step": "check", "decide": d, "raw": raw2})
        reply, push, problems = c["reply"], c["push"], c["answer_problems"]
    cost = sum(c["input_tokens"] * PRICE_IN + c["output_tokens"] * PRICE_OUT for c in calls)
    total += cost
    results.append({"round": rnd, "set": name, "id": x["id"], "text": x["text"], "label": group(name, x), "file_label": x["label"], "topic": x["topic"],
                    "intent": (d["ai"] or {}).get("intent"), "topics": (d["ai"] or {}).get("topics"), "action": d["action"], "answer_mode": d["answer_mode"],
                    "answer_ok": None if problems is None else not problems, "answer_problems": problems, "reply": reply, "push": push, "qa_data": d.get("qa_data"),
                    "calls": calls, "cost_usd": cost, "started_at": started, "seconds": round(time.perf_counter() - t0, 3), "fake": FAKE, "sha256": WANT})
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        json.dump(results, f, ensure_ascii=False, indent=1)
    print("r" + str(rnd), x["id"], "|", (d["ai"] or {}).get("topics"), "|", d["answer_mode"] or d["action"], "|", "" if problems is None else ("送出 AI 回答" if not problems else "轉給店家"), "| 累計 US$", round(total, 5))
if "--slice" in flags:
    bad = []
    for r in results:
        for c in r["calls"]:
            if c["stop_reason"] != "end_turn":
                bad.append(r["id"] + "：" + c["step"] + " 沒有正常結束（" + str(c["stop_reason"]) + "）")
        if r["intent"] is None:
            bad.append(r["id"] + "：Read Message 回傳的不是 JSON")
        if r["answer_mode"] != "ai":
            bad.append(r["id"] + "：沒有走到 AI（" + str(r["answer_mode"] or r["action"]) + "）")
        if "AI 回傳的不是 JSON" in (r["answer_problems"] or []):
            bad.append(r["id"] + "：Answer Question 回傳的不是 JSON")
        if r["cost_usd"] > 0.0015:
            bad.append(r["id"] + "：一句花了 US$" + str(round(r["cost_usd"], 5)) + "，比估計的 0.0006 高太多")
    print("薄片檢查：" + ("沒有問題，可以往下跑" if not bad else "不要往下跑。" + "；".join(bad)))
print("寫出", OUT, "，", len(results), "筆，合計 US$", round(total, 6))
