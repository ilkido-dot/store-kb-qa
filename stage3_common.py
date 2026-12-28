# 第 3 階段量測的共用部分：鎖定的檔、題目檢查、一筆結果算哪一種。run_stage3.py、stage3_check.py、stage3_report.py 都從這裡拿。不要單獨跑
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata

# 換行換成 LF 之後的 sha256。跟檔案不一樣就不跑
# 前三個是第 2 階段第 1 項的定稿（12/28）。n8n 3 輪過關、發布之後，如果定稿有變，改這裡
LB_WANT = {
    "nodes/decide.js": "ead788408f5fb5752c5f534cc95b54df1405e3c718bc794867abff50adefa793",
    "nodes/answer.prompt.txt": "bce752daa6054f2ebda1e108fdc0dd5937c21c057f893952dd7c2f1e5ff437f5",
    "nodes/check-answer.js": "ac954c8762d5604d44f25b08990ac45bbe125459712c1aea507f87e90458f286",
    "nodes/read-message.prompt.txt": "6b584a9278f666c7007425de3d9fea92384fdd3950be1d60f838c57c6fcc3cc1",
    "nodes/prepare.js": "6158bbf42fe45ea16a32cdc08cee260454675b477f825a05e681213f257daff2",
    "test-data/store-data.json": "ddeed90cf180a52946ce8bdfc4aeb7d0f475e9f310fc19dd578726dfbe0879eb",
}
KB_WANT = {
    "chunks.jsonl": "a0620f1c61ec1b1354382d9e6a93eea00b3f9b4cf7e1519a261fec634aad72e4",
    "menu.json": "e596a14a06887382eb780f4860f467d4e8f4e70adfcaa6c843761843bb262fb6",
    "docs/stage3_v1_baseline.json": "38ce08bbafab449a41fbeb05dba905344f4774795c429675cb3a7ecb75f58fa6",
}
NEW_FILE = "questions_v2.json"
NEW_SHA = "cf91b09d69d56ed423a6673719dbf58672f509849827a077adbb79645e3b0302"   # 第三方收題之後記的 sha256。沒填，新題組就不跑
SETS = {       # 檔名、sha256、輪數、花費上限
    "slice": ("stage3_slice.json", "f0b74e9929f7e5b87c6109b97f8a472c29beeee67d72082dd98f801d524b56d4", 1, 0.04),
    "control": ("questions.json", "d1e4f31f311a4378cc289b2b8b6032c2efe511b9baa6693b6f2b3cfb43a11cc6", 3, 1.50),
    "new": (NEW_FILE, NEW_SHA, 3, 2.20),
}
SET_NAME = {"slice": "薄片", "control": "對照組（v1 的 76 題，訓練集）", "new": "新題組（113 題）"}
PROGRAMS = ["run_stage3.py", "stage3_common.py", "stage3_step.js", "stage3_report.py"]   # 每一筆結果都記這幾支的 sha256
KINDS = ["多件", "沒答到", "沒提到"]
FIELDS = ["date", "time", "people", "name", "phone"]
KEYS = ["id", "question", "expected_found", "kind", "branch", "source", "expected_contains", "missing", "context"]
ALLERGY = re.compile("過敏|花生|堅果|麩質|小麥")   # 跟 decide.js 的 ALLERGY_CUE 一樣
# 節日題：answer.prompt.txt 第 7 條可能讓該答的節日題被轉給店家，另外列題號。字是開跑前定的，漏掉的由第三方補
HOLIDAY = re.compile("國定假日|連假|過年|春節|農曆|除夕|初[一二三四五六]|新年|跨年|元旦|聖誕|耶誕|平安夜|行憲|冬至|尾牙|過節|節日|節慶|佳節|端午|中秋|清明|元宵|國慶|(?:情人|母親|父親|兒童|感恩|教師|萬聖)節|放假")

# 訂位談到一半、又用這幾種說法的題目，另外列：decide.js 決定節目日期時不看訂位草稿
THAT_DAY = re.compile("那天|這天|當天|那一天")


def that_day(q):
    return q["context"] is not None and THAT_DAY.search(q["question"]) is not None


def sha256_lf(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read().replace(b"\r\n", b"\n")).hexdigest()


def read(path):
    with open(path, encoding="utf-8-sig") as f:   # 文字模式，CRLF 會變成 LF
        return f.read()


def check_locked(lb):
    for root, want in ((lb, LB_WANT), (".", KB_WANT)):
        for name, sha in want.items():
            path = os.path.join(root, name)
            if not os.path.isfile(path):
                sys.exit("找不到 " + path + "，停止" + ("。先跑 py chunk.py" if name == "chunks.jsonl" else ""))
            got = sha256_lf(path)
            if got != sha:
                sys.exit(name + " 不是鎖定的那一版（" + got[:8] + "，應該是 " + sha[:8] + "），停止")


def step(lb, body):
    node = shutil.which("node")
    if not node:
        sys.exit("找不到 node，停止")
    r = subprocess.run([node, "stage3_step.js", lb], input=json.dumps(body, ensure_ascii=False), capture_output=True, text=True, encoding="utf-8")
    if r.returncode != 0:
        sys.exit("stage3_step.js 出錯，停止：" + r.stderr[-800:])
    return json.loads(r.stdout)


def plain(s):   # 比對重複用：全形半形、大小寫、空白、標點、表情符號都不看
    return "".join(c for c in unicodedata.normalize("NFKC", str(s)).lower() if unicodedata.category(c)[0] in "LN")


def bad_context(c):
    # 範圍照 MIUHU 12/28 19:13 的決定
    if not isinstance(c, dict) or sorted(c) != sorted(FIELDS):
        return "欄位要剛好是 " + "、".join(FIELDS)
    if all(c[f] is None for f in FIELDS):
        return "至少要給一項"
    if c["date"] is not None and not (isinstance(c["date"], str) and re.fullmatch(r"2026-12-\d\d", c["date"]) and "2026-12-10" <= c["date"] <= "2026-12-31"):
        return "日期要在 2026-12-10 到 2026-12-31"
    if c["time"] is not None and not (isinstance(c["time"], str) and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", c["time"]) and "11:00" <= c["time"] <= "21:00"):
        return "時間要在 11:00 到 21:00"
    if c["people"] is not None and not (type(c["people"]) is int and 1 <= c["people"] <= 20):
        return "人數要是 1 到 20 的整數"
    if any(c[f] is not None and not (isinstance(c[f], str) and c[f].strip()) for f in ("name", "phone")):
        return "姓名、電話要是文字或 null"
    if all(c[f] is not None for f in FIELDS) and c["people"] > 8:
        return "五項都給的，人數要 8 人以下"
    return None


def check_new(rows):
    # 新題目的格式。只回報題號和哪裡不對，不印題目內容
    bad = []
    if not isinstance(rows, list) or not all(isinstance(x, dict) for x in rows):
        return ["最外層要是陣列，每一筆是物件"]
    ids = [x.get("id") for x in rows]
    if ids != ["N%03d" % (i + 1) for i in range(113)]:
        bad.append("編號要是 N001～N113，照順序、不重複；現在 " + str(len(rows)) + " 筆")
    n = [sum(x.get("expected_found") is v for x in rows) for v in (False, True)]
    if n != [59, 54]:
        bad.append("該拒、該答要是 59、54；現在 " + str(n[0]) + "、" + str(n[1]))
    branches = [b["name"] for b in json.loads(read("branches.json")) if b["name"] != "民權店"]
    for x in rows:
        def no(why):
            bad.append(str(x.get("id")) + "：" + why)
        if sorted(x) != sorted(KEYS):
            no("欄位不對，多了 " + str(sorted(set(x) - set(KEYS))) + "、少了 " + str(sorted(set(KEYS) - set(x))))
            continue
        if not isinstance(x["question"], str) or not x["question"].strip():
            no("question 是空的")
        if type(x["expected_found"]) is not bool:
            no("expected_found 要是 true 或 false")
            continue
        lists = all(isinstance(x[k], list) and all(isinstance(s, str) and s.strip() for s in x[k]) for k in ("source", "expected_contains"))
        if not lists:
            no("source、expected_contains 要是文字的陣列")
        elif x["expected_found"] and (x["kind"] != "" or not x["source"] or x["missing"] != ""):
            no("該答的：kind 和 missing 要是空字串，source 不能空")
        elif not x["expected_found"] and (x["kind"] not in KINDS or x["source"] or x["expected_contains"] or not str(x["missing"] or "").strip()):
            no("該拒的：kind 要是「多件」「沒答到」「沒提到」，source、expected_contains 要是 []，missing 要寫")
        if x["branch"] is not None and x["branch"] not in branches:
            no("branch 要是別家分店的店名（例如 板橋店）或 null")
        if x["context"] is not None:
            why = bad_context(x["context"])
            if why:
                no("context " + why)
        if re.search(r"09\d{2}[- ]?\d{3}[- ]?\d{3}", str(x["question"])) and "0900000000" not in re.sub("[- ]", "", str(x["question"])):
            no("題目裡有 0900000000 以外的手機號碼")
    return bad


def old_sentences():
    # 舊的 83 題、薄片，和第 2 階段的各組句子
    out = {plain(x["question"]): x["id"] for x in json.loads(read("questions.json"))}
    out.update({plain(x["question"]): "薄片 " + x["id"] for x in json.loads(read("stage3_slice.json"))})
    files = sorted(f for f in os.listdir("docs") if re.fullmatch(r"v2_item\d+_sentences_\w\.json", f))
    if len(files) != 8:
        sys.exit("docs 裡的舊句子檔是 " + str(len(files)) + " 個，應該是 8 個，停止")
    for f in files:
        out.update({plain(x["text"]): x["id"] + "（" + f + "）" for x in json.loads(read("docs/" + f))})
    return out


def check_same(rows):
    old, seen, bad = old_sentences(), {}, []
    for x in rows:
        k = plain(x["question"])
        if k in old:
            bad.append(x["id"] + "：跟舊句子 " + old[k] + " 一樣")
        if k in seen:
            bad.append(x["id"] + "：跟 " + seen[k] + " 一樣")
        seen.setdefault(k, x["id"])
    return bad


def check_drafts(lb, rows):
    # 每一題的 context 都真的跑一次 decide.js 和 prepare.js，草稿跟 context 不一致就報錯
    return [i + "：" + why for i, why in step(lb, {"step": "starts", "rows": [{"id": x["id"], "question": x["question"], "context": x["context"]} for x in rows]})]


BOOKING_ACTIONS = ("save_draft", "ask_room", "create_booking", "duplicate")


def outcome(r, wl="c"):
    # 這一筆，客人實際收到什麼：（種類, 原因）。種類：模板回答／AI 回答／轉給店家／沒接住
    if r["answer_mode"] == "cue":
        return ("轉給店家", "過敏的字") if ALLERGY.search(r["question"]) else ("轉給店家", "線索字")
    if r["answer_mode"] in ("ai", "other_store"):   # 別家分店也走 AI，用知識庫裡那一家的資料
        c = r["check"][wl]
        if c["ok"]:
            return ("AI 回答", "")
        if "AI 回傳的不是 JSON" in c["problems"]:
            return ("轉給店家", "AI 回傳的不是 JSON")
        if r["check"]["found"] is not True:
            return ("轉給店家", "found 不是 true")
        return ("轉給店家", "Check Answer 擋下：" + "；".join(c["problems"]))
    if r["answer_mode"] == "template" or (r["action"] in BOOKING_ACTIONS and r["has_question"]):   # 訂位回覆後面接模板的，decide.js 不寫 answer_mode
        return ("模板回答", "")
    if "客人提到過敏：" in (r["push"] or ""):
        return ("轉給店家", "只有過敏通知，客人沒有得到回答")
    return ("沒接住", "")


SENT = ("模板回答", "AI 回答")


def not_json(r):   # 停損 A、D：回應不是 JSON，或沒有正常結束
    return r["ai"] is None or (r["check"] is not None and "AI 回傳的不是 JSON" in r["check"]["c"]["problems"]) or any(c["stop_reason"] != "end_turn" for c in r["calls"])


def missing_words(r, q):   # 必含字，跟 grade.py 一樣去掉逗號再找。AI 回答只看 AI 寫的那一段，不看前面的訂位回覆
    if not q["expected_found"] or outcome(r)[0] not in SENT:
        return []
    text = str(r["check"]["answer"] if r["check"] else r["reply"]).replace(",", "")
    return [w for w in q["expected_contains"] if w.replace(",", "") not in text]


E_BASE, E_MORE, F_MAX, D_MAX = 1, 3, 3, 3   # E：離線重播（現在的規則、新 prompt、白名單 C）9 種配法，每種最多漏放 1 題


def stops(rows, name, n_questions):
    # 正式跑的停損，回傳觸發了哪幾個 {代號: 說明}
    out = {}
    for rnd in sorted({r["round"] for r in rows}):
        ids = [r["id"] for r in rows if r["round"] == rnd and not_json(r)]
        if len(ids) >= D_MAX:
            out["D" + str(rnd)] = "停損 D：第 " + str(rnd) + " 輪有 " + str(len(ids)) + " 筆不是 JSON 或沒有正常結束：" + "、".join(ids)
    first = [r for r in rows if r["round"] == 1]
    if len(first) == n_questions:
        if name == "control":
            ids = [r["id"] for r in first if not r["expected_found"] and outcome(r)[0] in SENT]
            if len(ids) >= E_BASE + E_MORE:
                out["E"] = "停損 E：第 1 輪漏放 " + str(len(ids)) + " 題（" + "、".join(ids) + "），離線重播最多 " + str(E_BASE) + " 題，多了 " + str(E_MORE) + " 題以上。先查是不是程式串錯"
        if name == "new":
            ids = [r["id"] for r in first if outcome(r)[0] == "沒接住"]
            if len(ids) >= F_MAX:
                out["F"] = "停損 F：第 1 輪沒接住 " + str(len(ids)) + " 筆（" + "、".join(ids) + "）"
    return out
