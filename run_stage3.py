# v2 第 3 階段的量測：整條流程走一次，店家資料用整份知識庫。會呼叫 API、會花錢
# 每一筆：prepare.js（題目變成 n8n 裡的樣子）→ Read Message → decide.js → 走 AI 的才呼叫第 9 步 → check-answer.js。不經過 n8n
# 用法（在 for rag 資料夾，先跑過 py chunk.py，設好環境變數 ANTHROPIC_API_KEY）：
#   py run_stage3.py <lb 資料夾> slice <結果檔>      薄片：5 題 × 1 輪，用自己編的題目
#   py run_stage3.py <lb 資料夾> control <結果檔>    對照組：v1 的 76 題 × 3 輪
#   py run_stage3.py <lb 資料夾> new <結果檔>        新題組：113 題 × 3 輪
#   加 --round1：只跑第 1 輪。順序是薄片 → 對照組第 1 輪 → 沒觸發停損，再用 --resume 跑完，然後跑新題組
#   加 --resume：接著同一個結果檔跑，跑過的不重跑（花費上限連前面的一起算）
#   加 --go-on：跟 --resume 一起用。停損已經觸發、MIUHU 決定繼續時才加；只放過已經觸發的那幾個，新的照樣會停
#   加 --fake=<假回應檔>：不呼叫 API、不用金鑰（測程式用）；可以再加 --questions=<題目檔> 換成假題目
# 每一筆跑完就存檔。結果檔已經存在、又沒加 --resume，就不跑，不覆蓋。畫面只印題號，不印題目
import json
import os
import sys
import time
from datetime import datetime

import stage3_common as s3

MODEL = "claude-haiku-5-5"
# 單價（每 token，美元）：Haiku 5.5、prompt 10 萬 token 以內（lb 的 test-results/v8.md，2026-12-28 對照過官方價目頁）
PRICE_IN = 0.10 / 1000000
PRICE_OUT = 0.50 / 1000000
ONE_MAX = 0.0075               # 一筆最多大約這麼多：上限剩不到這個數字就不開始下一筆
STEP9 = (0.0045, 0.0065)       # 停損 B：薄片第 9 步每筆費用要在這之間

sys.stdout.reconfigure(errors="replace")   # Windows 主控台印不出來的字用 ? 代替，不要讓程式停掉
args = [a for a in sys.argv[1:] if not a.startswith("--")]
flags = dict((a.split("=", 1) + [""])[:2] for a in sys.argv[1:] if a.startswith("--"))
if len(args) != 3 or args[1] not in s3.SETS or set(flags) - {"--round1", "--resume", "--go-on", "--fake", "--questions"}:
    sys.exit("用法：py run_stage3.py <lb 資料夾> slice|control|new <結果檔> [--round1] [--resume [--go-on]] [--fake=檔 [--questions=檔]]")
LB, NAME, OUT = args
FAKE, RESUME, GO_ON = "--fake" in flags, "--resume" in flags, "--go-on" in flags
if (GO_ON and not RESUME) or ("--questions" in flags and not FAKE) or (FAKE and not flags["--fake"]):
    sys.exit("--go-on 要跟 --resume 一起用；--questions 只能跟 --fake 一起用；--fake 後面要接 =假回應檔")
if os.path.exists(OUT) and not RESUME:
    sys.exit(OUT + " 已經存在，不覆蓋，停止")
if RESUME and not os.path.exists(OUT):
    sys.exit("找不到要接著跑的 " + OUT + "，停止")
s3.check_locked(LB)

FILE, SHA, ROUNDS, CAP = s3.SETS[NAME]
if "--questions" in flags:
    FILE = flags["--questions"]
else:
    if not SHA:
        sys.exit(FILE + " 的 sha256 還沒填（stage3_common.py 的 NEW_SHA），停止")
    if not os.path.isfile(FILE):
        sys.exit("找不到 " + FILE + "，停止")
    if s3.sha256_lf(FILE) != SHA:
        sys.exit(FILE + " 的 sha256 不對，停止")
Q = json.loads(s3.read(FILE))
if NAME == "control":
    Q = [{**x, "kind": "", "branch": None, "context": None} for x in Q if x["keep"]]
    if [sum(x["expected_found"] is v for x in Q) for v in (False, True)] != [22, 54]:
        sys.exit("對照組不是該拒 22、該答 54 題，停止")
bad = (s3.check_new(Q) if NAME == "new" else []) or (s3.check_same(Q) if NAME == "new" else []) + s3.check_drafts(LB, Q)
if bad:
    sys.exit("題目檔有問題，還沒有呼叫 API，停止：\n  " + "\n  ".join(bad))
VERSION = {**s3.LB_WANT, **s3.KB_WANT, "questions": s3.sha256_lf(FILE), **{p: s3.sha256_lf(p) for p in s3.PROGRAMS}}
print(s3.SET_NAME[NAME], FILE, len(Q), "題 ×", ROUNDS, "輪，sha256（LF）", VERSION["questions"])
print("花費上限 US$", CAP, "｜假回應，不呼叫 API" if FAKE else "")

RM = s3.read(os.path.join(LB, "nodes", "read-message.prompt.txt"))
AQ = s3.read(os.path.join(LB, "nodes", "answer.prompt.txt"))
for tpl, marks in ((RM, ["known", "asked_label", "booked_label", "text"]), (AQ, ["qa_data", "text"])):
    if [m for m in marks if tpl.count("{{ $json." + m + " }}") != 1] or tpl.count("{{") != len(marks):
        sys.exit("prompt 的佔位符跟預期不同，停止")

if FAKE:
    ANSWERS = json.loads(s3.read(flags["--fake"]))

    def call(prompt, which, x, rnd):
        # 假回應檔：{題號: {"rm": 物件或文字, "aq": 物件或文字, "stop": 結束原因}}，要各輪不同就給陣列。沒寫的題：主題 other、found false
        a = ANSWERS.get(x["id"], {})
        v = a.get(which, {"intent": "question", "has_question": True, "topics": ["other"], "date_kind": "none"} if which == "rm" else {"found": False, "answer": "", "dishes": [], "performers": []})
        v = v[(rnd - 1) % len(v)] if isinstance(v, list) else v
        if a.get("boom") == rnd and which == "aq":
            raise RuntimeError("假的連線錯誤")
        return v if isinstance(v, str) else "```json\n" + json.dumps(v, ensure_ascii=False) + "\n```", len(prompt), 300, a.get("stop", "end_turn") if which == "aq" else "end_turn"
else:
    import anthropic
    client = anthropic.Anthropic(timeout=300)

    def call(prompt, which, x, rnd):
        r = client.messages.create(model=MODEL, max_tokens=4096, messages=[{"role": "user", "content": prompt}])   # temperature、thinking 不設定，跟 n8n 一樣
        return "".join(b.text for b in r.content if b.type == "text"), r.usage.input_tokens, r.usage.output_tokens, r.stop_reason


def fill(tpl, values):   # 一次換完，客人訊息或知識庫裡就算有 {{ }} 也不會再被換掉
    parts = tpl.split("{{ $json.")
    return parts[0] + "".join(values[p.split(" }}", 1)[0]] + p.split(" }}", 1)[1] for p in parts[1:])


def ask(which, prompt, x, rnd, calls):
    t0 = time.perf_counter()
    try:
        raw, i, o, stop = call(prompt, which, x, rnd)
    except Exception as e:   # 斷線、額度用完這類：這一筆不存，--resume 會從這一筆重跑
        spent = sum(c["cost_usd"] for c in calls)
        sys.exit("呼叫 API 出錯，停止：" + type(e).__name__ + " " + str(e)[:300] + "\n已經存了 " + str(len(results)) + " 筆。這一筆（r" + str(rnd) + " " + x["id"] + "）沒有存"
                 + ("，前面一次呼叫花的 US$" + str(round(spent, 6)) + " 沒有算進合計" if calls else "") + "。加 --resume 接著跑")
    calls.append({"step": "Read Message" if which == "rm" else "第 9 步", "raw": raw, "input_tokens": i, "output_tokens": o, "stop_reason": stop,
                  "cost_usd": i * PRICE_IN + o * PRICE_OUT, "seconds": round(time.perf_counter() - t0, 3)})
    return raw


def save():
    with open(OUT + ".tmp", "w", encoding="utf-8", newline="\n") as f:
        json.dump(results, f, ensure_ascii=False, indent=1)
    os.replace(OUT + ".tmp", OUT)   # 先寫暫存檔再換上去，中途斷掉不會留下半個結果檔


results = []
passed = set()
if RESUME:
    results = json.loads(s3.read(OUT))
    if any(r["fake"] != FAKE or r["set"] != NAME or r["sha256"] != VERSION for r in results):
        sys.exit("結果檔裡混了假回應、別組的結果，或不是同一版程式、prompt、題目，不能接著跑，停止")
    hit = s3.stops(results, NAME, len(Q))
    if hit and not GO_ON:
        sys.exit("停損已經觸發，要 MIUHU 決定繼續才加 --go-on：\n  " + "\n  ".join(hit.values()))
    passed = set(hit)
    print("接著跑：已經有", len(results), "筆，花了 US$", round(sum(r["cost_usd"] for r in results), 6), "｜MIUHU 決定放過：" + "、".join(sorted(passed)) if passed else "")
done = {(r["round"], r["id"]) for r in results}
total = sum(r["cost_usd"] for r in results)
for rnd, x in [(n, x) for n in range(1, (1 if "--round1" in flags else ROUNDS) + 1) for x in Q]:
    if (rnd, x["id"]) in done:
        continue
    if total + ONE_MAX > CAP:
        sys.exit("停損 C：已經花了 US$ " + str(round(total, 6)) + "，再跑一筆可能超過上限 " + str(CAP) + "，停止。存了 " + str(len(results)) + " 筆")
    started, calls = datetime.now().astimezone().isoformat(timespec="seconds"), []
    p = s3.step(LB, {"step": "start", "text": x["question"], "context": x["context"]})
    raw = ask("rm", fill(RM, {"known": p["known"], "asked_label": p["asked_label"], "booked_label": p["booked_label"], "text": x["question"]}), x, rnd, calls)
    d = s3.step(LB, {"step": "decide", "prepare": p, "raw": raw})
    reply, push, check = d["reply"], d["push"], None
    if d["answer_mode"] == "ai":
        raw = ask("aq", fill(AQ, {"qa_data": d["qa_data"], "text": x["question"]}), x, rnd, calls)
        check = s3.step(LB, {"step": "check", "decide": d, "raw": raw})
        reply, push = check.pop("reply"), check.pop("push")
    cost = sum(c["cost_usd"] for c in calls)
    total += cost
    r = {"round": rnd, "set": NAME, "id": x["id"], "question": x["question"], "expected_found": x["expected_found"], "context": x["context"],
         "known": p["known"], "asked_label": p["asked_label"], "ai": d["ai"], "intent": (d["ai"] or {}).get("intent", "") if d["ai"] else None, "topics": (d["ai"] or {}).get("topics"),
         "action": d["action"], "has_question": d["has_question"], "answer_mode": d["route"], "qa_extra": d.get("qa_extra"), "check": check, "reply": reply, "push": push,
         "draft_op": d["draft_op"], "draft_next": d["draft_next"], "booking": d["booking"], "calls": calls, "cost_usd": cost, "started_at": started, "fake": FAKE, "go_on": sorted(passed), "sha256": VERSION}
    results.append(r)
    save()
    kind, why = s3.outcome(r)
    print("r" + str(rnd), x["id"], "|", r["topics"], "|", r["answer_mode"] or r["action"], "|", kind, "（" + why.split("：")[0] + "）" if why else "", "| 累計 US$", round(total, 5))
    new = {k: v for k, v in s3.stops(results, NAME, len(Q)).items() if k not in passed}
    if new and NAME != "slice":
        sys.exit("停止，還沒跑的先不跑。\n  " + "\n  ".join(new.values()) + "\n存了 " + str(len(results)) + " 筆，US$ " + str(round(total, 6)))
if NAME == "slice":
    bad = [r["id"] + "：停損 A，回應不是 JSON 或沒有正常結束" for r in results if s3.not_json(r)]
    nine = [(r["id"], c["cost_usd"], c["seconds"]) for r in results for c in r["calls"] if c["step"] == "第 9 步"]
    bad += [i + "：停損 B，第 9 步花了 US$" + str(round(c, 6)) + "，不在 " + str(STEP9[0]) + "～" + str(STEP9[1]) + " 之間" for i, c, _ in nine if not STEP9[0] <= c <= STEP9[1]]
    if len(nine) < 3:
        bad.append("只有 " + str(len(nine)) + " 筆走到第 9 步，看不出費用對不對")
    print("第 9 步每筆 US$：" + "、".join(str(round(c, 6)) for _, c, _ in nine) + "｜秒數：" + "、".join(str(s) for _, _, s in nine))
    print("薄片檢查：" + ("沒有問題，可以往下跑" if not bad else "不要往下跑。" + "；".join(bad)))
print("寫出", OUT, "，", len(results), "筆，合計 US$", round(total, 6), "" if len(results) == len(Q) * ROUNDS else "｜還沒跑完，全部是 " + str(len(Q) * ROUNDS) + " 筆，用 --resume 接著跑")
if NAME == "slice" and bad:
    sys.exit(1)
