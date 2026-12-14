# 確認 README 的「## 判讀方式」那一節，跟 848994b 預先登記的版本逐字相同
# 用法：在 for rag 資料夾裡執行  py check_prereg.py
# 做法：用標題把整節切出來（從「## 判讀方式」那一行，到下一個以「## 」開頭的行之前），
#       兩邊的換行都統一成 LF，再一行一行比。不看行號，所以 README 前面加了內容也不會誤判。
import difflib
import subprocess
import sys

BASE = "848994b"
TITLE = "## 判讀方式"


def cut(text, name):
    # 回傳：這一節的每一行、從第幾行開始、到第幾行結束（行號從 1 算）
    lines = text.replace("\r\n", "\n").split("\n")
    starts = []
    for i in range(len(lines)):
        if lines[i].startswith(TITLE):
            starts.append(i)
    if len(starts) != 1:
        print(name, "裡以「" + TITLE + "」開頭的行有", len(starts), "個，應該剛好 1 個，停止")
        sys.exit(2)
    start = starts[0]
    end = len(lines)
    for i in range(start + 1, len(lines)):
        if lines[i].startswith("## "):
            end = i
            break
    return lines[start:end], start + 1, end


old = subprocess.run(["git", "show", BASE + ":README.md"], capture_output=True)
if old.returncode != 0:
    print("讀不到", BASE + ":README.md：", old.stderr.decode("utf-8", "replace").strip())
    sys.exit(2)
old_text = old.stdout.decode("utf-8")
with open("README.md", "rb") as f:
    new_text = f.read().decode("utf-8")

old_part, old_from, old_to = cut(old_text, BASE + ":README.md")
new_part, new_from, new_to = cut(new_text, "README.md")

print(BASE + ":README.md：第", old_from, "～", old_to, "行，共", len(old_part), "行")
print("README.md（目前）：第", new_from, "～", new_to, "行，共", len(new_part), "行")
if old_part == new_part:
    print("逐字相同：是")
    sys.exit(0)

print("逐字相同：否，不一樣的行：")
matcher = difflib.SequenceMatcher(a=old_part, b=new_part, autojunk=False)
for tag, i1, i2, j1, j2 in matcher.get_opcodes():
    if tag == "equal":
        continue
    for k in range(i1, i2):
        print("  848994b 第", old_from + k, "行 -", old_part[k])
    for k in range(j1, j2):
        print("  目前    第", new_from + k, "行 +", new_part[k])
sys.exit(1)
