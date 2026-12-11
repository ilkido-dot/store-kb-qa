import json
import os
import re
import anthropic

MODEL = "claude-haiku-5-5"
PICK = ["Q01", "Q15", "Q81", "Q82", "Q83"]
DRY_RUN = False  
PRICE_IN = 0.10 / 1000000
PRICE_OUT = 0.50 / 1000000

chunks = []
with open("chunks.jsonl", encoding="utf-8") as f:
    for line in f:
        chunks.append(json.loads(line))

branches = set()
for name in os.listdir("branches"):
    if name.endswith(".md"):
        branches.add(name[:-3])

with open("questions.json", encoding="utf-8") as f:
    questions = json.load(f)

RULES = """你是連鎖餐廳的 LINE 客服，只能根據上面的「知識庫」回答，知識庫以外的事一律當成不知道。
規則：
1. 知識庫裡找得到答案：用繁體中文、口語、親切地回答，100 字以內。時間、價格、店名照知識庫寫，不要改。
2. 知識庫裡找不到答案：found 填 false，answer 填空字串。不要猜。
3. chunk_ids 填你回答時用到的段落 id，也就是每段前面方括號裡的字。
只回傳一個 JSON 物件，不要加任何說明文字：
{"found": true 或 false, "answer": "給客人的回答", "chunk_ids": ["用到的段落 id"]}"""

client = None
if not DRY_RUN:
    client = anthropic.Anthropic()
results = []
for qid in PICK:
    q = None
    for x in questions:
        if x["id"] == qid:
            q = x
    picked = set()
    for b in branches:
        if b in q["question"] or b[:-1] in q["question"]:
            picked.add(b)
    if not picked:
        picked = {"民權店"}
    kept = []
    for c in chunks:
        name = c["file"][:-3]
        if name not in branches or name in picked:
            kept.append(c)
    kb = "\n\n".join("[" + c["id"] + "]\n" + c["text"] for c in kept)

    if DRY_RUN:
        print(qid, "| 挑到", sorted(picked), "| 段數", len(kept), "| 知識庫字元", len(kb))
        continue

    prompt = "知識庫：\n" + kb + "\n\n" + RULES + "\n\n客人訊息：\n" + q["question"]
    resp = client.messages.create(
        model=MODEL,
        max_tokens=4000,
        messages=[{"role": "user", "content": prompt}],
    )
    text = ""
    for b in resp.content:
        if b.type == "text":
            text = text + b.text
    parsed = None
    m = re.search(r"\{.*\}", text, re.S)
    if m:
        try:
            parsed = json.loads(m.group(0))
        except json.JSONDecodeError:
            parsed = None
    cost = resp.usage.input_tokens * PRICE_IN + resp.usage.output_tokens * PRICE_OUT
    results.append({
        "id": qid,
        "question": q["question"],
        "picked": sorted(picked),
        "parsed": parsed,
        "raw": text,
        "stop_reason": resp.stop_reason,
        "input_tokens": resp.usage.input_tokens,
        "output_tokens": resp.usage.output_tokens,
        "cost_usd": cost,
    })
    print(qid, "| 挑到", sorted(picked), "| JSON", "OK" if parsed else "失敗", "| in", resp.usage.input_tokens, "| out", resp.usage.output_tokens, "| US$", round(cost, 5))
    print("   ", parsed)

if not DRY_RUN:
    with open("results_b.json", "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=1)
    print("寫出 results_b.json，", len(results), "題")