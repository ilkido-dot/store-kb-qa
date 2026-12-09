import json
import os
import sys

with open(sys.argv[1], encoding="utf-8") as f:
    results = json.load(f)
with open("questions.json", encoding="utf-8") as f:
    questions = json.load(f)
qs = {}
for q in questions:
    qs[q["id"]] = q

branches = set()
for name in os.listdir("branches"):
    if name.endswith(".md"):
        branches.add(name[:-3])

right = 0
wrong_branch = 0
refuse_total = 0
refuse_ok = 0
tokens_in = 0
cost = 0
for r in results:
    q = qs[r["id"]]
    p = r["parsed"] or {}
    answer = str(p.get("answer", "")).replace(",", "")

    ok = p.get("found") == q["expected_found"]
    for c in q["expected_contains"]:
        if c.replace(",", "") not in answer:
            ok = False

    cited = set()
    for cid in p.get("chunk_ids", []):
        if cid.split("#")[0] in branches:
            cited.add(cid.split("#")[0])
    allowed = set()
    for cid in q["expected_chunk_ids"]:
        if cid.split("#")[0] in branches:
            allowed.add(cid.split("#")[0])
    if not allowed:
        allowed = {"民權店"}
    wrong = cited - allowed

    if ok:
        right = right + 1
    if wrong:
        wrong_branch = wrong_branch + 1
    if not q["expected_found"]:
        refuse_total = refuse_total + 1
        if p.get("found") is False:
            refuse_ok = refuse_ok + 1
    tokens_in = tokens_in + r["input_tokens"]
    cost = cost + r["cost_usd"]
    print(r["id"], "對" if ok else "錯", "| 答錯分店", sorted(wrong) if wrong else "無", "| in", r["input_tokens"], "| US$", round(r["cost_usd"], 5))

n = len(results)
print("---")
print("答對率", right, "/", n)
print("答錯分店", wrong_branch, "/", n)
print("該拒答有拒答", refuse_ok, "/", refuse_total)
print("平均 input_tokens", round(tokens_in / n))
print("每題成本 US$", round(cost / n, 5), "／ 合計 US$", round(cost, 5))