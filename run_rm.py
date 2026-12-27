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

# prompt 是 n8n 第 1 步 Read Message 的原文（rm_prompt.txt），客人當成新客人；temperature、thinking 不設定，跟 n8n 一樣
# 用法：py run_rm.py <結果檔> [--prompt <prompt 檔>] [題號 ...]
#   --prompt：改用別的 prompt 檔（v2 第 2、3 項量新 prompt 用）；不給就用 rm_prompt.txt，跟 v1 一樣

out = sys.argv[1]
if os.path.exists(out):
    print(out, "已經存在，不覆蓋，停止")
    sys.exit()

with open("questions.json", encoding="utf-8") as f:
    questions = json.load(f)

args = sys.argv[2:]
prompt_file = "rm_prompt.txt"
if "--prompt" in args:
    i = args.index("--prompt")
    if i + 1 >= len(args):
        print("--prompt 後面要接 prompt 檔名，停止")
        sys.exit()
    prompt_file = args[i + 1]
    args = args[:i] + args[i + 2:]
if not os.path.isfile(prompt_file):
    print("找不到 prompt 檔", prompt_file, "，停止")
    sys.exit()

if len(args) > 0:
    pick = args
else:
    pick = []
    for x in questions:
        if x["keep"]:
            pick.append(x["id"])
print("要跑的題數：", len(pick))

with open(prompt_file, encoding="utf-8") as f:
    template = f.read()
for p in ["{{ $json.known }}", "{{ $json.asked_label }}", "{{ $json.booked_label }}", "{{ $json.text }}"]:
    if p not in template:
        print(prompt_file, "裡找不到佔位符", p, "，停止")
        sys.exit()

# 開跑時記下這次用的檔案的 sha256，每一筆結果都帶著，之後查得到是哪一版跑的。
# sha256 是把 CRLF 換成 LF 之後算的，同一份內容在 Windows 和 Linux 算出來一樣。
def sha256_lf(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read().replace(b"\r\n", b"\n")).hexdigest()


prompt_sha256 = sha256_lf(prompt_file)
print(prompt_file, "sha256：", prompt_sha256)

client = anthropic.Anthropic()
results = []
for qid in pick:
    q = None
    for x in questions:
        if x["id"] == qid:
            q = x
    prompt = (template.replace("{{ $json.known }}", "（還沒有任何資料）")
            .replace("{{ $json.asked_label }}", "（沒有）")
            .replace("{{ $json.booked_label }}", "（沒有）")
            .replace("{{ $json.text }}", q["question"]))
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
    })
    with open(out, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=1)
    print(qid, "| JSON", "OK" if parsed else "失敗", "| stop", resp.stop_reason, "| intent", (parsed or {}).get("intent"), "| 有問題", (parsed or {}).get("has_question"), "| 主題", (parsed or {}).get("topics"), "| US$", round(cost, 5), "|", latency_s, "秒")

print("寫出", out, "，", len(results), "題")