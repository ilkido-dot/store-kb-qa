import json

with open("branches.json", encoding="utf-8") as f:
    branches = json.load(f)

with open("../lb/test-data/store-data.json", encoding="utf-8") as f:
    store = json.load(f)

print("分店數：", len(branches))
print("store 的鍵：", list(store.keys()))
print("檢查4 表演筆數：", len(store["performances"]), "（應為 102）")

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

store_perf = None
for item in store["store_info"]:
    if item["key"] == "performance":
        store_perf = item["value"]

print("檢查5 表演說明：", store_perf)
print("檢查5 有提到週一：", "週一" in store_perf)  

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

HERE = Path(__file__).resolve().parent

md_files = []
for p in sorted(HERE.rglob("*.md")):
    if "lb" in p.parts:
        continue
    if p.name in ("ABSENT.md", "README.md"):
        continue
    md_files.append(p)

all_text = ""
for p in md_files:
    all_text = all_text + p.read_text(encoding="utf-8")

print("檢查6 掃了幾個檔：", len(md_files))
for word in ["蛋糕", "牛", "寵物"]:
    print("檢查6", word, "出現", all_text.count(word), "次")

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