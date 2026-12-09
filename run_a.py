import json
import os
import re
import sys
import anthropic

MODEL = "claude-haiku-5-5"
# 單價（每 token，美元）：Haiku 5.5、prompt 10 萬 token 以內；已對照官方價目頁（2026-12-07）
PRICE_IN = 0.10 / 1000000
PRICE_OUT = 0.50 / 1000000
# temperature、thinking 不設定，和 n8n 第 9 步相同
out = sys.argv[1]
if os.path.exists(out):
    print(out, "已經存在，不覆蓋，停止")
    sys.exit()

chunks = []
with open("chunks.jsonl", encoding="utf-8") as f:
    for line in f:
        chunks.append(json.loads(line))
print("段數：", len(chunks))
if len(chunks) != 708:
    print("段數不是 708，chunks.jsonl 可能是舊的，停止")
    sys.exit()
kb = "\n\n".join("[" + c["id"] + "]\n" + c["text"] for c in chunks)

with open("questions.json", encoding="utf-8") as f:
    questions = json.load(f)

if len(sys.argv) > 2:
    pick = sys.argv[2:]
else:
    pick = []
    for x in questions:
        if x["keep"]:
            pick.append(x["id"])
print("要跑的題數：", len(pick))

with open("answer_prompt.txt", encoding="utf-8") as f:
    template = f.read()
if "{{ $json.qa_data }}" not in template or "{{ $json.text }}" not in template:
    print("answer_prompt.txt 裡找不到佔位符，停止")
    sys.exit()

client = anthropic.Anthropic()
results = []
for qid in pick:
    q = None
    for x in questions:
        if x["id"] == qid:
            q = x
    prompt = template.replace("{{ $json.qa_data }}", kb).replace("{{ $json.text }}", q["question"])
    resp = client.messages.create(
        model=MODEL,
        max_tokens=4096,
        messages=[{"role": "user", "content": prompt}],
    )
    text = ""
    thinking = ""
    for b in resp.content:
        if b.type == "text":
            text = text + b.text
        elif b.type == "thinking":
            thinking = thinking + b.thinking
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
        "parsed": parsed,
        "raw": text,
        "stop_reason": resp.stop_reason,
        "thinking": thinking,
        "input_tokens": resp.usage.input_tokens,
        "output_tokens": resp.usage.output_tokens,
        "cost_usd": cost,
    })
    with open(out, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=1)
    print(qid, "| JSON", "OK" if parsed else "失敗", "| stop", resp.stop_reason, "| in", resp.usage.input_tokens, "| out", resp.usage.output_tokens, "| US$", round(cost, 5))
    print("   ", parsed)

print("寫出", out, "，", len(results), "題")