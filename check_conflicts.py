import hashlib
import json
import sys

with open("branches.json", encoding="utf-8") as f:
    branches = json.load(f)

with open("../lb/test-data/store-data.json", encoding="utf-8") as f:
    store = json.load(f)

print("分店數：", len(branches))
print("store 的鍵：", list(store.keys()))
fails = []  # 不符的項目；最後有任何一項就 sys.exit(1)

print("檢查4 表演筆數：", len(store["performances"]), "（應為 102）")
if len(store["performances"]) != 102:
    fails.append("檢查4")

minquan = None
for b in branches:
    if b["name"] == "民權店":
        minquan = b

store_hours = None
for item in store["store_info"]:
    if item["key"] == "hours":
        store_hours = item["value"]

print("檢查1 branches：", minquan["hours"])
print("檢查1 store_info：", store_hours)
print("檢查1 包含關係：", minquan["hours"] in store_hours)
if minquan["hours"] not in store_hours:
    fails.append("檢查1")

store_perf = None
for item in store["store_info"]:
    if item["key"] == "performance":
        store_perf = item["value"]

print("檢查5 表演說明：", store_perf)
print("檢查5 有提到週一：", "週一" in store_perf)
if "週一" not in store_perf:
    fails.append("檢查5")

with open("../lb/nodes/decide.js", encoding="utf-8") as f:
    js_lines = f.readlines()

start = None
for i, line in enumerate(js_lines):
    if "const ROOMS" in line:
        start = i

print("檢查2 decide.js 的 ROOMS：")
for line in js_lines[start:start + 5]:
    print("   ", line.rstrip())
    
from pathlib import Path

from corpus import corpus_files

HERE = Path(__file__).resolve().parent

md_files = corpus_files()

all_text = ""
for p in md_files:
    all_text = all_text + p.read_text(encoding="utf-8")

# 第六項：該拒的題目裡，能用「這個詞在語料裡要是 0 次」保護的 9 題，
# 是 README「22 題該拒的分類」裡「刻意排除」和「語料完全沒提」那兩類。英文字不分大小寫。
# 另外 13 題沒辦法這樣保護，見第七項。
REFUSAL_WORDS = [
    ("Q15", "狗"),
    ("Q19", "蛋糕"),
    ("Q17", "wifi"),
    ("Q17", "無線網路"),
    ("Q56", "活的"),
    ("Q56", "冷凍"),
    ("Q63", "味精"),
    ("Q69", "會員"),
    ("Q69", "集點"),
    ("Q70", "拖鞋"),
    ("Q74", "菜單上沒有"),
    ("Q76", "喝到飽"),
    ("Q76", "吃到飽"),
]

print("檢查6 掃了幾個檔：", len(md_files))
lower_text = all_text.lower()
not_zero = []
for qid, word in REFUSAL_WORDS:
    n = lower_text.count(word.lower())
    print("檢查6", qid, word, "出現", n, "次（應為 0）")
    if n > 0:
        not_zero.append(qid + " " + word)
for word in ["牛", "寵物"]:
    print("檢查6", word, "出現", all_text.count(word), "次")
print("檢查6 表裡的詞不是 0 次的：", len(not_zero), not_zero, "（應為 0）")
if not_zero:
    fails.append("檢查6")

with open("menu.json", encoding="utf-8") as f:
    menu = json.load(f)

bad = 0
for old in store["menu"]:
    found = None
    for new in menu:
        if new["name"] == old["name"]:
            found = new

    if found is None:
        print("檢查3 新菜單裡找不到：", old["name"])
        bad = bad + 1
        continue

    for key in ["category", "price", "description", "tags"]:
        if old[key] != found[key]:
            print("檢查3 不符：", old["name"], key, "舊:", old[key], "新:", found[key])
            bad = bad + 1

print("檢查3 既有 12 道，不符處：", bad, "（應為 0）")
if bad != 0:
    fails.append("檢查3")

# 第七項：另外 13 題（語料有相關內容、多件式）記下每題相關的語料檔和 sha256，
# 在 refusal_related_files.json。sha256 是把 CRLF 換成 LF 之後算的，換一台電腦 clone 不會誤報。
# 檔案內容變了，就印出受影響的題號，要人工重看那幾題的標註；重看完，用 --save-sha 重寫 sha256。
RELATED = HERE / "refusal_related_files.json"
with open(RELATED, encoding="utf-8") as f:
    related = json.load(f)


def sha256_lf(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


corpus_names = []
for p in md_files:
    corpus_names.append(p.relative_to(HERE).as_posix())

listed = []
for q in related["questions"].values():
    for name in q["files"]:
        if name not in listed:
            listed.append(name)
listed.sort()

not_corpus = []
for name in listed:
    if name not in corpus_names:
        not_corpus.append(name)
print("檢查7 對照檔列了、但不是語料的檔：", not_corpus, "（應為 []）")
if not_corpus:
    fails.append("檢查7 不是語料")

if "--save-sha" in sys.argv:
    related["sha256_lf"] = {}
    for name in listed:
        related["sha256_lf"][name] = sha256_lf(HERE / name)
    with open(RELATED, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(related, ensure_ascii=False, indent=2) + "\n")
    print("檢查7 已重寫 sha256：", len(listed), "個檔")

changed = []
for name in listed:
    p = HERE / name
    if not p.is_file() or related["sha256_lf"].get(name) != sha256_lf(p):
        changed.append(name)

print("檢查7", len(related["questions"]), "題對照的語料檔：", len(listed), "個，內容變了的：", len(changed), "（應為 0）")
if changed:
    print("檢查7 變了的檔：", changed)
    for qid, q in related["questions"].items():
        hit = []
        for name in q["files"]:
            if name in changed:
                hit.append(name)
        if hit:
            print("檢查7 要人工重看標註：", qid, hit)
    fails.append("檢查7 內容變了")

# 檢查2 只印出 decide.js 的 ROOMS 給人看，沒有判斷條件，不算進結束碼。
print("結果：", "全部符合" if not fails else f"不符 {len(fails)} 項 {fails}", "（檢查2 只印出，不判斷）")
sys.exit(1 if fails else 0)
