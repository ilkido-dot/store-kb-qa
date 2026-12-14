import hashlib
import json
import os
import re
import sys
import time
from datetime import datetime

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

# 開跑時記下這次用的檔案的 sha256，每一筆結果都帶著，之後查得到是哪一版跑的。
# sha256 是把 CRLF 換成 LF 之後算的，同一份內容在 Windows 和 Linux 算出來一樣。
def sha256_lf(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read().replace(b"\r\n", b"\n")).hexdigest()


prompt_sha256 = sha256_lf("answer_prompt.txt")
print("answer_prompt.txt sha256：", prompt_sha256)
chunks_sha256 = sha256_lf("chunks.jsonl")
print("chunks.jsonl sha256：", chunks_sha256)

client = anthropic.Anthropic()
results = []
for qid in pick:
    q = None
    for x in questions:
        if x["id"] == qid:
            q = x
    prompt = template.replace("{{ $json.qa_data }}", kb).replace("{{ $json.text }}", q["question"])
    started_at = datetime.now().astimezone().isoformat(timespec="seconds")
    t0 = time.perf_counter()
    resp = client.messages.create(
        model=MODEL,
        max_tokens=4096,
        messages=[{"role": "user", "content": prompt}],
    )
    latency_s = round(time.perf_counter() - t0, 3)  # 從送出到收到完整回應的秒數，含網路；SDK 自動重試的話也算在內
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
        "started_at": started_at,
        "latency_s": latency_s,
        "response_id": getattr(resp, "id", None),        # 用 getattr：萬一取不到，也不會在存檔之前出錯
        "response_model": getattr(resp, "model", None),
        "prompt_sha256": prompt_sha256,
        "chunks_sha256": chunks_sha256,
    })
    with open(out, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=1)
    print(qid, "| JSON", "OK" if parsed else "失敗", "| stop", resp.stop_reason, "| in", resp.usage.input_tokens, "| out", resp.usage.output_tokens, "| US$", round(cost, 5), "|", latency_s, "秒")
    print("   ", parsed)

print("寫出", out, "，", len(results), "題")