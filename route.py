import json
import re
import sys

# 照 n8n-line-booking 的 decide.js，判斷新客人的訊息走哪一條路：第 9 步、模板、沒接住
TOPICS = ["hours", "room", "performance", "menu", "other"]
TEMPLATE_TOPICS = ["hours", "room", "performance"]
INTENTS = ["booking", "question", "cancel", "change", "confirm", "deny", "other"]


def blank(v):
    return v is None or v == ""


def to_int(v):
    # 跟 decide.js 的 int() 一樣：整數，或全是數字的字串
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, str) and re.fullmatch(r"[0-9]+", v.strip()):
        return int(v.strip())
    return None


def gave_something(p):
    # 這則訊息有沒有給任何訂位資料
    if not blank(p.get("date_kind")) and p.get("date_kind") != "none":
        return True
    if to_int(p.get("hour")) is not None or bool(p.get("period")):
        return True
    for f in ["people", "name", "phone"]:
        if not blank(p.get(f)):
            return True
    return p.get("room_type") in ["small", "large", "any"]


def answer_path(topics):
    # 主題全部是營業時間、包廂、表演就套模板；其他（包括沒有主題）交給第 9 步
    if len(topics) > 0 and all(t in TEMPLATE_TOPICS for t in topics):
        return "模板"
    return "第 9 步"


def route(p):
    if not isinstance(p, dict):
        return "沒接住"            # Read Message 回傳的不是 JSON
    intent = p.get("intent")
    if intent == "cancel_or_change":
        intent = "cancel"
    if intent not in INTENTS:
        intent = "other"
    topics = []
    if isinstance(p.get("topics"), list):
        for t in p["topics"]:
            if t in TOPICS and t not in topics:
                topics.append(t)
    if intent in ["cancel", "change"]:
        return "沒接住"            # 新客人沒有訂位，只會回「查不到您之後的訂位」
    if intent == "question":
        return answer_path(topics)
    if intent != "booking" and not gave_something(p):
        return "沒接住"            # 只回招呼語
    if p.get("has_question") is True:
        return answer_path(topics)
    return "沒接住"                # 讀成訂位，但沒標出有問題


with open("questions.json", encoding="utf-8") as f:
    questions = json.load(f)
should_answer = {}
for q in questions:
    should_answer[q["id"]] = q["expected_found"]

paths = {}
for name in sys.argv[1:]:
    with open(name, encoding="utf-8") as f:
        results = json.load(f)
    for x in results:
        p = x["parsed"]
        path = route(p)
        intent = None
        topics = None
        if isinstance(p, dict):
            intent = p.get("intent")
            topics = p.get("topics")
        print(name, x["id"], path, intent, topics)
        if x["id"] not in paths:
            paths[x["id"]] = []
        paths[x["id"]].append(path)

leak = []
missed = []
for qid in paths:
    if should_answer[qid] is False and "模板" in paths[qid]:
        leak.append(qid)
    if "沒接住" in paths[qid]:
        missed.append(qid)
count = {"第 9 步": 0, "模板": 0, "沒接住": 0}
for qid in paths:
    for path in paths[qid]:
        count[path] = count[path] + 1
print("--- 每條路的筆數：第 9 步", count["第 9 步"], "| 模板", count["模板"], "| 沒接住", count["沒接住"], "| 合計", count["第 9 步"] + count["模板"] + count["沒接住"])
print("--- 模板路徑漏放（該拒、任一輪走模板）：", len(leak), leak)
print("--- 沒接住（任一輪，該答該拒都算）：", len(missed), missed)