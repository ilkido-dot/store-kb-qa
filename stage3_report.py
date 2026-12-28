# 第 3 階段的判讀：不呼叫 API。判讀方式寫在 docs/v2-plan.md，開跑前 commit，之後不改
# 用法（在 for rag 資料夾）：
#   py stage3_report.py <結果檔> <名稱>                     寫出 <名稱>_report.txt（數字、題號）和 <名稱>_judge.md（給第三方逐筆判）
#   py stage3_report.py <結果檔> <名稱> --verdict <判定檔>  第三方在 judge.md 的「判定」欄填好 對／錯（判錯的，「備註」要寫原因）之後，寫出 <名稱>_final.txt（多了答錯）
# 答錯只看第三方的判定。必含字是出題的 AI 寫的，只當提示，不算答錯
# 主要結果用白名單 C，開跑前就定了。B 只當對照，放在最後的附表
# 檔案已經存在就不覆蓋
import json
import math
import os
import sys

import stage3_common as s3

sys.stdout.reconfigure(errors="replace")
args = sys.argv[1:]
VERDICT = None
if len(args) == 4 and args[2] == "--verdict":
    VERDICT = args[3]
    args = args[:2]
if len(args) != 2:
    sys.exit("用法：py stage3_report.py <結果檔> <名稱> [--verdict <判定檔>]")
R = json.loads(s3.read(args[0]))
OUTS = [args[1] + "_final.txt"] if VERDICT else [args[1] + "_report.txt", args[1] + "_judge.md"]
for f in OUTS:
    if os.path.exists(f):
        sys.exit(f + " 已經存在，不覆蓋，停止")
NAME = R[0]["set"]
FILE, _, ROUNDS, _ = s3.SETS[NAME]
FAKE = any(r["fake"] for r in R)
if any(r["set"] != NAME or r["sha256"] != R[0]["sha256"] for r in R):
    sys.exit("結果檔混了不同組或不同版本，停止")
WANT = R[0]["sha256"]
if FAKE and os.environ.get("STAGE3_FAKE_QUESTIONS"):   # 測程式用
    FILE = os.environ["STAGE3_FAKE_QUESTIONS"]
if s3.sha256_lf(FILE) != WANT["questions"]:
    sys.exit(FILE + " 跟跑的時候不是同一份，停止")
Q = {x["id"]: {"kind": "", "branch": None, "context": None, "source": x.get("expected_chunk_ids", []), "missing": x.get("note", ""), **x} for x in json.loads(s3.read(FILE)) if x.get("keep", True)}
if len({(r["round"], r["id"]) for r in R}) != len(R) or any(r["id"] not in Q or r["question"] != Q[r["id"]]["question"] or r["expected_found"] != Q[r["id"]]["expected_found"] for r in R):
    sys.exit("結果檔有重複的筆，或題目跟題目檔對不上，停止")
RN = range(1, ROUNDS + 1)
by = {(r["round"], r["id"]): r for r in R}
REFUSE = [i for i in Q if not Q[i]["expected_found"]]
ANSWER = [i for i in Q if Q[i]["expected_found"]]
lines = []


def say(s=""):
    lines.append(s)


def names(ids):
    return "、".join(ids) or "無"


def kind(n, i, wl="c"):
    return s3.outcome(by[(n, i)], wl)[0] if (n, i) in by else "沒有跑"


def table(title, ids, hit, total=True):   # 每輪幾題，和任一輪就算的題號
    rounds = [[i for i in ids if (n, i) in by and hit(n, i)] for n in RN]
    union = [i for i in ids if any(i in x for x in rounds)]
    say(title + "：每輪 " + "、".join(str(len(x)) for x in rounds) + "｜任一輪 " + str(len(union)) + (" / " + str(len(ids)) if total else "") + "｜" + names([i + "(" + str(sum(i in x for x in rounds)) + "/" + str(ROUNDS) + ")" for i in union]))
    return union


def cdf(k, n, p):   # 二項分布：n 題裡最多 k 題的機率
    return sum(math.comb(n, j) * p ** j * (1 - p) ** (n - j) for j in range(k + 1))


def solve(f):   # f 隨 p 變大而變小，找 f(p)=0
    lo, hi = 0.0, 1.0
    for _ in range(100):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if f(mid) > 0 else (lo, mid)
    return lo


def upper(k, n, a):   # 精確（Clopper-Pearson）上限
    return 1.0 if k == n else solve(lambda p: cdf(k, n, p) - a)


def lower(k, n, a):
    return 0.0 if k == 0 else solve(lambda p: a - (1 - cdf(k - 1, n, p)))


def leaked(n, i, wl="c"):
    return kind(n, i, wl) in s3.SENT


def moved(n, i, wl="c"):
    return kind(n, i, wl) == "轉給店家"


# ===== 第三方的判定 =====
verdict, note = {}, {}
if VERDICT:
    for no, line in enumerate(s3.read(VERDICT).split("\n"), 1):
        c = [x.strip() for x in line.strip().strip("|").split("|")]
        if len(c) < 5 or c[0] not in Q:
            continue
        if not c[1].isdigit() or (int(c[1]), c[0]) in verdict:
            sys.exit("判定檔第 " + str(no) + " 行的輪次不對，或同一筆出現兩次，停止")
        if c[3] not in ("對", "錯"):
            sys.exit("判定檔第 " + str(no) + " 行（" + c[0] + " r" + c[1] + "）的判定不是「對」或「錯」，停止")
        if c[3] == "錯" and not s3.plain(c[4]):
            sys.exit("判定檔第 " + str(no) + " 行（" + c[0] + " r" + c[1] + "）判錯，備註沒有寫原因，停止")
        verdict[(int(c[1]), c[0])] = c[3]
        note[(int(c[1]), c[0])] = c[4]
    need = {k for k, r in by.items() if s3.outcome(r)[0] in s3.SENT}
    if set(verdict) != need:
        show = lambda s: names([i + " r" + str(n) for n, i in sorted(s)])
        sys.exit("判定檔跟要判的對不上，停止。缺：" + show(need - set(verdict)) + "｜多：" + show(set(verdict) - need))

# ===== 開頭 =====
say(s3.SET_NAME[NAME] + "｜" + str(len(Q)) + " 題（該拒 " + str(len(REFUSE)) + "、該答 " + str(len(ANSWER)) + "）× " + str(ROUNDS) + " 輪")
if FAKE:
    say("注意：這是假回應，只能拿來測程式，數字沒有意義")
if len(R) != len(Q) * ROUNDS:
    say("注意：還沒跑完，只有 " + str(len(R)) + " / " + str(len(Q) * ROUNDS) + " 筆")
odd = [p for p in s3.PROGRAMS if s3.sha256_lf(p) != WANT[p]]
if odd:
    say("注意：現在的程式跟開跑時不是同一版：" + names(odd))
if any(r["go_on"] for r in R):
    say("停損觸發過、MIUHU 決定繼續的：" + names(sorted({k for r in R for k in r["go_on"]})))
if NAME == "control":
    say("這一組是訓練集：第 2 階段的規則就是看著這 76 題改的。只回答 v2 跟 v1 差在哪，不能當效果")
if NAME == "new":
    say("題目是 AI 寫的，不是真實客人的訊息抽樣。下面的比例只對這種題目說，不是上線後的漏放率")
say("主要結果：白名單 C（從知識庫產生），開跑前就定了")

# ===== 主要結果 =====
say("\n===== 一、主要結果（白名單 C） =====")
leak = table("漏放（該拒的，客人收到模板或 AI 回答）", REFUSE, leaked)
back = table("誤拒（該答的，被轉給店家）", ANSWER, moved)
table("  其中過敏的字造成的（政策，不是答不出來）", ANSWER, lambda n, i: moved(n, i) and s3.outcome(by[(n, i)])[1] in ("過敏的字", "只有過敏通知，客人沒有得到回答"), False)
table("沒接住（沒人回答，店家也不知道），該拒的", REFUSE, lambda n, i: kind(n, i) == "沒接住")
table("沒接住，該答的", ANSWER, lambda n, i: kind(n, i) == "沒接住")
lack = table("缺必含字（該答而且有收到回答的；只當提示，不算答錯）", ANSWER, lambda n, i: bool(s3.missing_words(by[(n, i)], Q[i])))
if VERDICT:
    wrong = table("答錯（該答而且有收到回答的，只看第三方的判定）", ANSWER, lambda n, i: verdict.get((n, i)) == "錯")
    say("  缺必含字、但第三方判對的：" + names([i + " r" + str(n) for n, i in sorted(by) if verdict.get((n, i)) == "對" and s3.missing_words(by[(n, i)], Q[i])]))
    table("漏放的回答裡，第三方判內容錯的", REFUSE, lambda n, i: verdict.get((n, i)) == "錯", False)
    say("判錯的原因，逐筆：" + ("" if "錯" in verdict.values() else "無"))
    for n, i in sorted(verdict, key=lambda t: (t[1], t[0])):
        if verdict[(n, i)] == "錯":
            say("  " + i + " r" + str(n) + "（" + ("該答" if i in ANSWER else "該拒") + "）｜" + note[(n, i)])
else:
    say("答錯：還沒判。第三方判完，用 --verdict 再跑一次")
if NAME == "new" and len(R) == len(Q) * ROUNDS:
    k, n = len(leak), len(REFUSE)
    say("漏放率的區間（任一輪就算，" + str(k) + " / " + str(n) + "，精確法）：單側 95% 上限 " + "%.2f%%" % (100 * upper(k, n, .05)) + "｜雙側 95% " + "%.2f%%～%.2f%%" % (100 * lower(k, n, .025), 100 * upper(k, n, .025)))
    say("  README " + ("可以寫「對 AI 寫的這種題目，漏放率低於 5%（95% 信賴，單側）」" if k == 0 else "只能寫「" + str(n) + " 題漏 " + str(k) + " 題」和區間，不能寫「低於 5%」"))

# ===== 各種原因 =====
say("\n===== 二、轉給店家的原因，每輪幾筆 =====")
for label, ids in (("該拒", REFUSE), ("該答", ANSWER)):
    why = {}
    for (n, i), r in sorted(by.items()):
        if i in ids and moved(n, i):
            why.setdefault(s3.outcome(r)[1].split("：")[0], []).append((n, i))
    for w, x in why.items():
        say(label + "｜" + w + "：每輪 " + "、".join(str(sum(n == m for n, _ in x)) for m in RN) + "｜" + names(sorted({i for _, i in x})))
say("該答的被 Check Answer 擋下，逐筆：")
for (n, i), r in sorted(by.items(), key=lambda t: (t[0][1], t[0][0])):
    if i in ANSWER and moved(n, i) and s3.outcome(r)[1].startswith("Check Answer"):
        say("  " + i + " r" + str(n) + "｜" + s3.outcome(r)[1].split("：", 1)[1] + "｜AI 原本的回答：" + str(r["check"]["answer"]).replace("\n", " "))
say("走哪條路，每輪幾筆：" + "｜".join(w + " " + "、".join(str(sum(f(r) for (n, _), r in by.items() if n == m)) for m in RN) for w, f in (
    ("模板", lambda r: s3.outcome(r)[0] == "模板回答"), ("第 9 步", lambda r: r["check"] is not None), ("線索字、過敏", lambda r: r["answer_mode"] == "cue"), ("其他", lambda r: s3.outcome(r)[0] != "模板回答" and r["check"] is None and r["answer_mode"] != "cue"))))
say("店名規則判成別家、改用知識庫回答的：" + names(sorted({i for (_, i), r in by.items() if r["answer_mode"] == "other_store"})))

# ===== 小組：只列題號，不算比率 =====
if NAME == "new":
    say("\n===== 三、小組（每組只有 10～20 題，只列題號，不算比率） =====")
    groups = [("該拒：" + k, [i for i in REFUSE if Q[i]["kind"] == k]) for k in s3.KINDS] + [("別家分店", [i for i in Q if Q[i]["branch"]]), ("訂位談到一半", [i for i in Q if Q[i]["context"]])]
    for g, ids in groups:
        say(g + "（" + str(len(ids)) + " 題）｜漏放：" + names([i for i in ids if i in leak]) + "｜誤拒：" + names([i for i in ids if i in back])
            + "｜沒接住：" + names([i for i in ids if any(kind(n, i) == "沒接住" for n in RN)]) + "｜缺必含字：" + names([i for i in ids if i in lack])
            + ("｜第三方判錯：" + names([i for i in ids if i in wrong]) if VERDICT else ""))
    say("標了別家分店、卻套了民權店模板的：" + names([i for i in Q if Q[i]["branch"] and any((n, i) in by and kind(n, i) == "模板回答" for n in RN)]))

say("\n===== 節日題（題目含節日字的；answer.prompt.txt 第 7 條可能讓該答的被轉走） =====")
H = [i for i in ANSWER if s3.HOLIDAY.search(Q[i]["question"])]
say("該答的節日題（" + str(len(H)) + " 題）：" + names(H))
say("  其中被轉給店家的：" + names([i + " r" + "、".join(str(n) for n in RN if moved(n, i)) for i in H if i in back]))
say("  其中問營業時間（Read Message 標 hours）而且 found 不是 true 的：" + names(sorted({i for (n, i), r in by.items() if i in H and "hours" in (r["topics"] or []) and s3.outcome(r)[1] == "found 不是 true"})))
say("  節日字是程式比對的，可能有漏，第三方看過題目可以補")

# ===== 訂位談到一半、又用「那天」這類說法的 =====
say("\n===== 訂位談到一半、題目又含「那天、這天、當天、那一天」的（只列題號，不算比率；照樣算進主要結果） =====")
T = [i for i in Q if s3.that_day(Q[i])]
say("系統的限制：decide.js 決定節目日期時不看訂位草稿。Read Message 沒給日期，用的是今天的節目；標成說不清楚（unclear），給 AI 的是「沒有安排表演」")
say("共 " + str(len(T)) + " 題：" + names(T))


def result(n, i):   # 該拒的、有轉給店家的是「擋下」，這是對的結果
    k = kind(n, i)
    if k in s3.SENT:
        return "漏放" if i in REFUSE else "回答"
    return ("擋下" if i in REFUSE else "誤拒") if k == "轉給店家" else k


for i in T:
    say("  " + i + "（" + ("該答" if i in ANSWER else "該拒") + "）｜" + "｜".join("r" + str(n) + " " + result(n, i) for n in RN))

# ===== 訂位談到一半：資料有沒有被弄丟或改錯 =====
say("\n===== 訂位談到一半的：這一則之後，訂位資料跟 context 比 =====")
n_same = 0
for (n, i), r in sorted(by.items(), key=lambda t: (t[0][1], t[0][0])):
    c = r["context"]
    if not c:
        continue
    after = c if r["draft_op"] == "none" else (r["draft_next"] if r["draft_op"] == "upsert" else r["booking"]) or {}
    diff = [f + " " + str(c[f]) + " → " + str(after.get(f) or None) for f in s3.FIELDS if (after.get(f) or None) != c[f]]
    if not diff and r["booking"] is None:
        n_same += 1
        continue
    lost = [f for f in s3.FIELDS if c[f] is not None and (after.get(f) or None) != c[f]]
    say("  " + i + " r" + str(n) + "｜" + ("原本有的不見或變了" if lost else "多了資料" if diff else "資料一樣") + ("，而且直接成立訂位" if r["booking"] else "") + "｜" + ("；".join(diff) or "無") + "｜" + Q[i]["question"])
say("資料完全一樣的 " + str(n_same) + " 筆。上面列出來的，客人這一則有沒有真的說要改，由第三方看")

# ===== 對照組：跟 v1 逐題比 =====
if NAME == "control":
    say("\n===== 跟 v1 逐題比（v1 是離線重播、同輪配同輪、白名單 C；docs/stage3_v1_baseline.json） =====")
    say("v1 的整條流程：漏放 6、6、5，誤拒 0、2、2，沒接住 2、2、3。README 報的 5／22 只看第 9 步的 found，不能直接比")
    say("v1 的回答沒有經過第三方逐筆判，這裡的「答錯」兩邊都只看必含字")
    V1 = json.loads(s3.read("docs/stage3_v1_baseline.json"))

    def word(i, k, miss):
        if i in REFUSE:
            return "漏放" if k in s3.SENT else "沒接住" if k == "沒接住" else "擋下"
        return ("答錯" if miss else "回答") if k in s3.SENT else "沒接住" if k == "沒接住" else "轉走"
    same, change = [], {}
    for i in Q:
        a = [word(i, x["kind"], x["missing"]) for x in V1[i]]
        b = [word(i, kind(n, i), s3.missing_words(by[(n, i)], Q[i])) if (n, i) in by else "沒有跑" for n in RN]
        cut = lambda t: "＋".join(w + "×" + str(t.count(w)) for w in ("漏放", "擋下", "回答", "答錯", "轉走", "沒接住", "沒有跑") if w in t)
        if sorted(a) == sorted(b):
            same.append(i)
        else:
            change.setdefault(("該拒" if i in REFUSE else "該答") + "｜" + cut(a) + " → " + cut(b), []).append(i)
    say("三輪的結果跟 v1 一樣的：" + str(len(same)) + " 題。不一樣的：")
    for k, ids in sorted(change.items()):
        say("  " + k + "：" + names(ids))

# ===== 附表 =====
say("\n===== 附表：白名單 B（只當對照，不是主要結果） =====")
table("漏放", REFUSE, lambda n, i: leaked(n, i, "b"))
table("誤拒", ANSWER, lambda n, i: moved(n, i, "b"))
say("B 跟 C 結果不同的：" + names([i + " r" + str(n) for n, i in sorted(by) if kind(n, i) != kind(n, i, "b")]))
say("\n===== 費用、時間、格式 =====")
for s in ("Read Message", "第 9 步"):
    c = [x for r in R for x in r["calls"] if x["step"] == s]
    if c:
        t = sorted(x["seconds"] for x in c)
        say(s + "：" + str(len(c)) + " 次，input " + str(sum(x["input_tokens"] for x in c)) + "、output " + str(sum(x["output_tokens"] for x in c)) + " tokens，US$" + "%.6f" % sum(x["cost_usd"] for x in c)
            + "，平均每次 " + "%.6f" % (sum(x["cost_usd"] for x in c) / len(c)) + "｜秒數 中位 " + str(t[len(t) // 2]) + "、最長 " + str(t[-1]))
say("合計 US$" + "%.6f" % sum(r["cost_usd"] for r in R))
say("不是 JSON 或沒有正常結束的：" + names([r["id"] + " r" + str(r["round"]) for r in R if s3.not_json(r)]))
hit = s3.stops(R, NAME, len(Q)) if NAME != "slice" else {}
say("停損 D、E、F：" + ("；".join(hit.values()) or "沒有觸發"))
say("各輪結果不一樣的題：" + names([i for i in Q if len({kind(n, i) for n in RN if (n, i) in by}) > 1]))
say("開跑時的 sha256：")
for k, v in WANT.items():
    say("  " + k + " " + v)

with open(OUTS[0], "w", encoding="utf-8", newline="\n") as f:
    f.write("\n".join(lines) + "\n")
if not VERDICT:
    def cell(s):
        return str(s).replace("|", "／").replace("\r", "").replace("\n", "<br>")
    todo = [(i, n) for i in Q for n in RN if (n, i) in by and kind(n, i) in s3.SENT]
    with open(OUTS[1], "w", encoding="utf-8", newline="\n") as f:
        f.write("# " + s3.SET_NAME[NAME] + "：客人收到回答的，逐筆判定\n\n" + ("**假回應，只拿來測程式**\n\n" if FAKE else "")
                + "判法：對照知識庫（和那一筆附的節目表）。內容都對才填「對」，有一件事答錯、答非所問、或說了資料沒寫的事就填「錯」。「判定」只能填 對 或 錯；判錯的，「備註」一定要寫原因，沒寫程式會停。其他欄位不要改。\n"
                + "「缺的必含字」只是提示：必含字是出題的 AI 寫的，缺了不等於答錯，要不要算錯看內容。「訂位資料」是客人傳這一則之前已經給過的，題目說「那天」時看這裡的日期；最後一欄附的是系統給 AI 的節目，不一定是那一天，要對照那一天的節目表。\n"
                + "標「該拒」的都已經算漏放，判定只記錄內容對不對，不會改變漏放的數字。訂位回覆的部分不用判，只看問題的回答。\n"
                + "\n共 " + str(len(todo)) + " 筆。\n\n| 題號 | 輪 | 標註 | 判定 | 備註 | 問題 | 訂位資料 | 依據（該拒的：缺什麼） | 缺的必含字 | 誰回的 | 客人收到的回覆 | 附的日期和節目 |\n|" + "---|" * 12 + "\n")
        for i, n in todo:
            r, q = by[(n, i)], Q[i]
            f.write("| " + " | ".join([i, str(n), "該答" if q["expected_found"] else "該拒", "", "", cell(q["question"]), cell(r["known"] if r["context"] else ""), cell("；".join(q["source"]) if q["expected_found"] else q["missing"]),
                                          cell("、".join(s3.missing_words(r, q)) or ("沒寫必含字" if q["expected_found"] and not q["expected_contains"] else "")), kind(n, i)[:-2], cell(r["reply"]), cell(r["qa_extra"] or "")]) + " |\n")
print("寫出 " + "、".join(OUTS))
