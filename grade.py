import json
import os
import sys

print("以下只算第一個檔：" + sys.argv[1])
with open(sys.argv[1], encoding="utf-8") as f:
    results = json.load(f)
has_chunk_ids = False
for r in results:
    if isinstance(r["parsed"], dict) and "chunk_ids" in r["parsed"]:
        has_chunk_ids = True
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

    ok = (p.get("found") is True) == q["expected_found"]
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
        if p.get("found") is not True:
            refuse_ok = refuse_ok + 1
    tokens_in = tokens_in + r["input_tokens"]
    cost = cost + r["cost_usd"]
    branch_note = "不適用"
    if has_chunk_ids:
        branch_note = sorted(wrong) if wrong else "無"
    print(r["id"], "對" if ok else "錯", "| 答錯分店", branch_note, "| in", r["input_tokens"], "| US$", round(r["cost_usd"], 5))

n = len(results)
print("---")
print("答對率", right, "/", n)
if has_chunk_ids:
    print("答錯分店", wrong_branch, "/", n)
else:
    print("答錯分店 不適用（新 prompt 沒有 chunk_ids）")
print("該拒答有拒答", refuse_ok, "/", refuse_total)
print("平均 input_tokens", round(tokens_in / n))
print("每題成本 US$", round(cost / n, 5), "／ 合計 US$", round(cost, 5))


# ===== 預先登記的判讀（README「判讀方式」）：可以一次給好幾個檔，例如 r1 r2 r3 =====
STEP = ["Q27", "Q39", "Q44", "Q46", "Q58", "Q78"]       # 需要推一步
ASK = ["Q29", "Q39", "Q54", "Q57", "Q66"]               # 資料本身就說要問店家
CUE = {
    "過敏與食材": ["過敏", "花生", "堅果", "麩質", "小麥", "產地", "食材來源", "活的", "冷凍", "味精", "添加", "辣"],
    "優惠與會員": ["優惠", "折扣", "打折", "會員", "集點", "點數", "喝到飽", "吃到飽", "暢飲"],
    "店內規範": ["寵物", "狗", "貓", "蛋糕", "拖鞋", "服裝", "上台", "自己的麥克風", "自己帶樂器", "唱歌"],
    "點餐規定": ["先點菜", "預先點", "菜單上沒有", "菜單外", "請師傅", "盒子錢", "餐盒費"],
    "營運與設施": ["wifi", "無線網路", "颱風", "天災", "停電", "同一個老闆", "經營", "等多久", "隔音"],
    "訂金與付款": ["轉帳", "匯款", "訂金怎麼付"],
}


def answered(r):
    # 只有 JSON 的 true 算回答，跟上線的 Check Answer 一樣；JSON 解析失敗也算沒回答
    return isinstance(r["parsed"], dict) and r["parsed"].get("found") is True


def missing_words(r, q):
    # 跟上面「對／錯」同一種比對：去掉逗號後找子字串
    answer = str(r["parsed"].get("answer", "")).replace(",", "")
    miss = []
    for c in q["expected_contains"]:
        if c.replace(",", "") not in answer:
            miss.append(c)
    return miss


keep = []
for q in questions:
    if q["keep"]:
        keep.append(q["id"])

seen = []           # 給的檔裡出現過的計分題
leaks = {}          # 題號 → [(檔名, 回答)]
not_right = {}      # 題號 → [(檔名, 缺的字, 回答)]
all_cost = 0
all_in = 0
all_n = 0
print()
print("=== 預先登記的判讀 ===")
for name in sys.argv[1:]:
    with open(name, encoding="utf-8") as f:
        res = json.load(f)
    by_id = {}
    for r in res:
        by_id[r["id"]] = r
    n_answer = 0
    n_refuse = 0
    ok_answer = 0
    ok_refuse = 0
    false_refuse = []
    leak_here = []
    json_fail = []
    odd_found = []
    for qid in keep:
        if qid not in by_id:
            continue
        if qid not in seen:
            seen.append(qid)
        r = by_id[qid]
        q = qs[qid]
        if q["expected_found"]:
            n_answer = n_answer + 1
        else:
            n_refuse = n_refuse + 1
        if not isinstance(r["parsed"], dict):
            json_fail.append(qid)
        elif not isinstance(r["parsed"].get("found"), bool):
            odd_found.append(qid)
        if q["expected_found"] and answered(r):
            ok_answer = ok_answer + 1
            if q["expected_contains"]:
                miss = missing_words(r, q)
                if miss:
                    if qid not in not_right:
                        not_right[qid] = []
                    not_right[qid].append((name, miss, r["parsed"].get("answer")))
        elif q["expected_found"]:
            false_refuse.append(qid)
        elif answered(r):
            leak_here.append(qid)
            if qid not in leaks:
                leaks[qid] = []
            leaks[qid].append((name, r["parsed"].get("answer")))
        else:
            ok_refuse = ok_refuse + 1
        all_cost = all_cost + r["cost_usd"]
        all_in = all_in + r["input_tokens"]
        all_n = all_n + 1
    print(name, "| 計分題", n_answer + n_refuse)
    print("  該答＋答", ok_answer, "| 誤拒", len(false_refuse), "/", n_answer, "| 漏放", len(leak_here), "/", n_refuse, "| 該拒＋拒", ok_refuse)
    print("  JSON 解析失敗", json_fail, "| found 不是 true／false", odd_found)
    for qid in false_refuse:
        tags = []
        if qid in STEP:
            tags.append("需要推一步")
        if qid in ASK:
            tags.append("資料本身就說要問店家")
        print("  誤拒", qid, qs[qid]["question"], tags)

refuse_seen = 0
for qid in seen:
    if not qs[qid]["expected_found"]:
        refuse_seen = refuse_seen + 1
print("--- 漏放（任一輪就算）：", len(leaks), "/", refuse_seen)
for qid in sorted(leaks):
    print(" ", qid, qs[qid]["question"])
    for name, answer in leaks[qid]:
        print("    ", name, answer)
print("--- 答了但不對（該答、found 是 true、缺必含字）：", len(not_right), "題")
for qid in sorted(not_right):
    print(" ", qid, qs[qid]["question"])
    for name, miss, answer in not_right[qid]:
        print("    ", name, "缺", miss, answer)
print("--- 規則的代價（54 題該答裡，訊息含某類線索字的題數）")
all_hit = []
for cat in CUE:
    hit = []
    for qid in keep:
        if qs[qid]["expected_found"]:
            text = qs[qid]["question"].lower()
            for w in CUE[cat]:
                if w.lower() in text:
                    hit.append(qid)
                    break
    print(" ", cat, len(hit), hit)
    for qid in hit:
        if qid not in all_hit:
            all_hit.append(qid)
n_should = 0
for qid in keep:
    if qs[qid]["expected_found"]:
        n_should = n_should + 1
print("  合計（任一類，同一題只算一次）", len(all_hit), "/", n_should, sorted(all_hit))
per_q = all_cost / all_n
avg_in = all_in / all_n
print("--- 費用（usage 算的）：合計 US$", round(all_cost, 4), "| 每題 US$", round(per_q, 5), "| 平均 input", round(avg_in))
print("    一天 50 題，一個月（30 天）US$", round(per_q * 50 * 30, 2), "| prompt 變成現在的", round(100000 / avg_in, 2), "倍，才會超過 10 萬 token")
