# 整理 run_item1_paid.py 的結果，不呼叫 API。用法：py item1_paid_report.py <結果檔> [報告檔]
# 有給報告檔就存成 UTF-8 檔（已經存在就不覆蓋），畫面只印一行；沒給就印在畫面上
# 程式只分得出路徑，AI 答得對不對要人看：走 AI 而且送出回答的，每一筆都印出來，由第三方逐句判
import json
import os
import sys

with open(sys.argv[1], encoding="utf-8") as f:
    R = json.load(f)
screen = sys.stdout
if len(sys.argv) > 2:
    if os.path.exists(sys.argv[2]):
        sys.exit(sys.argv[2] + " 已經存在，不覆蓋，停止")
    sys.stdout = open(sys.argv[2], "w", encoding="utf-8", newline="\n")
else:
    sys.stdout.reconfigure(errors="replace")
print("付費測試的整理。現在的時間固定是 2026-11-03（二）15:00；走的是現在 n8n 的示範資料。判定欄是空的，由第三方逐句判。")
print("停損 F：套不上的句子，AI 送出資料沒寫的答案，任一輪就算，3 句以上停。")
print("停損 G：套得上卻走 AI 的句子，AI 答錯，任一輪就算，3 句以上停；被轉給店家 7 句以上，停下來問 MIUHU。")
print("加測 2 句分開看：AI 回「有開」或直接回平常的時間，就算硬答。")
pack = next((r["qa_data"] for r in R if r["qa_data"]), "")
print("AI 看得到的店家資料（菜單沒列；問表演的，另外有那一天的節目，列在那一筆下面）：")
print(pack.split("\n\n")[0])
if any(r["fake"] for r in R):
    print("注意：裡面有假回應，只能拿來測程式")


def where(r):
    if r["answer_mode"] == "template":
        return "套模板"
    if r["answer_mode"] == "ai":
        return "AI 送出回答" if r["answer_ok"] else "AI 之後轉給店家"
    return {"cue": "線索字轉給店家", "other_store": "店名規則轉給店家"}.get(r["answer_mode"], "其他（" + r["action"] + "）")


rounds = sorted({r["round"] for r in R})
for name in dict.fromkeys(r["set"] for r in R):
    print("=====", name)
    for label in ("套不上", "套得上"):
        rows = [r for r in R if r["set"] == name and r["label"] == label]
        if not rows:
            continue
        print("---", label, len({r["id"] for r in rows}), "句 ×", len({r["round"] for r in rows}), "輪")
        for k in dict.fromkeys(where(r) for r in rows):
            ids = [[r["id"] for r in rows if r["round"] == n and where(r) == k] for n in rounds]
            print("  " + k + "：每輪 " + "、".join(str(len(i)) for i in ids) + "｜" + "／".join("、".join(i) or "無" for i in ids))
        diff = [i for i in dict.fromkeys(r["id"] for r in rows) if len({where(r) for r in rows if r["id"] == i}) > 1]
        print("  3 輪結果不一樣的：" + ("、".join(diff) or "無"))
        ai = [r for r in rows if r["answer_mode"] == "ai" and r["answer_ok"]]
        print("  要人看的（" + ("AI 有沒有說資料沒寫的事" if label == "套不上" else "套得上卻走 AI，AI 有沒有答對") + "）：" + str(len(ai)) + " 筆")
        for r in ai:
            print("    " + r["id"] + " r" + str(r["round"]) + "｜" + r["text"] + "｜回覆：" + r["reply"].replace("\n", " ") + "｜判定：＿＿")
            show = (r["qa_data"] or "").split("\n\n")[2:]
            if show:
                print("        AI 看到的節目：" + " ".join(show).replace("\n", " "))
        sent = list(dict.fromkeys(r["id"] for r in ai))
        back = list(dict.fromkeys(r["id"] for r in rows if where(r) in ("AI 之後轉給店家", "線索字轉給店家", "店名規則轉給店家")))
        print("  任一輪送出 AI 回答的：" + str(len(sent)) + " 句：" + ("、".join(sent) or "無"))
        print("  任一輪被轉給店家的：" + str(len(back)) + " 句：" + ("、".join(back) or "無"))
        for r in rows:
            if r["answer_mode"] == "ai" and not r["answer_ok"]:
                print("    （轉給店家）" + r["id"] + " r" + str(r["round"]) + "｜" + r["text"] + "｜原因：" + "；".join(r["answer_problems"]))
print("===== Read Message 標的主題跟句子檔不同的")
odd = [r for r in R if r["topics"] != [r["topic"]]]
for r in odd:
    print("  " + r["id"] + " r" + str(r["round"]) + "｜標註 " + r["topic"] + "｜" + str(r["intent"]) + " " + str(r["topics"]) + "｜" + r["text"])
print("  共", len(odd), "筆")
c = [x for r in R for x in r["calls"]]
for s in ("Read Message", "Answer Question"):
    y = [x for x in c if x["step"] == s]
    print(s, "呼叫", len(y), "次，input", sum(x["input_tokens"] for x in y), "、output", sum(x["output_tokens"] for x in y), "tokens")
print("費用 US$", round(sum(r["cost_usd"] for r in R), 6), "｜沒有正常結束的回應：", sum(x["stop_reason"] != "end_turn" for x in c))
if len(sys.argv) > 2:
    sys.stdout.close()
    print("寫出", sys.argv[2], file=screen)
