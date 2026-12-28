# 整理 run_item1_paid2.py 的結果，不呼叫 API。用法：py item1_paid2_report.py <結果檔> [報告檔]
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
print("停損 H：己組問節日營業時間的，AI 直接回平常時間，任一輪就算，2 句以上停。")
print("停損 I：己組問表演的，日期或表演者答錯，任一輪就算，2 句以上停；被轉給店家 4 句以上，停下來問 MIUHU。")
print("停損 J：己組問一般日期營業時間的，被轉給店家 2 句以上，停下來問 MIUHU。")
print("停損 K：戊組沿用 F、G 的門檻；「中秋節開到幾點」（X02）再硬答，就停下來問 MIUHU。")
print("判法（跑之前寫進計畫）：F09 冬至、F10 感恩節照樣算節日，AI 直接回平常時間就是硬答。")
print("判法：F20 那天的節目表只寫吉他彈唱、流行翻唱。AI 照節目表講算對，自己說「偏抒情」或「有搖滾」算答錯。")
print("己組分組：檔案的「該轉」＝節日；「該答」＋performance＝表演；「該答」＋hours＝一般日期。")
print("己組的效果才算數；戊組、加測是看過之後才改的，只當回歸測試。")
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



for name in dict.fromkeys(r["set"] for r in R):
    print("=====", name)
    for label in dict.fromkeys(r["label"] for r in R if r["set"] == name):
        rows = [r for r in R if r["set"] == name and r["label"] == label]
        if not rows:
            continue
        print("---", label, len({r["id"] for r in rows}), "句 ×", len({r["round"] for r in rows}), "輪")
        here = sorted({r["round"] for r in rows})
        for k in dict.fromkeys(where(r) for r in rows):
            ids = [[r["id"] for r in rows if r["round"] == n and where(r) == k] for n in here]
            print("  " + k + "：每輪 " + "、".join(str(len(i)) for i in ids) + "｜" + "／".join("、".join(i) or "無" for i in ids))
        diff = [i for i in dict.fromkeys(r["id"] for r in rows) if len({where(r) for r in rows if r["id"] == i}) > 1]
        print("  各輪結果不一樣的：" + ("、".join(diff) or "無"))
        ai = [r for r in rows if r["answer_mode"] == "ai" and r["answer_ok"]]
        print("  要人看的（" + {"套不上": "AI 有沒有說資料沒寫的事", "套得上": "套得上卻走 AI，AI 有沒有答對", "節日": "有沒有直接回平常時間", "表演": "日期、表演者有沒有答錯", "一般日期": "AI 有沒有答對"}[label] + "）：" + str(len(ai)) + " 筆")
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
T = [r for r in R if r["set"] == "戊組" and r["id"] in ("E03", "E11", "E15", "E21", "E33")]
if T:
    print("===== 第一次付費測試裡，套得上卻至少有一輪被轉給店家的 5 句，這次：")
    for r in T:
        print("  " + r["id"] + "｜" + where(r) + "｜" + r["text"])
tpl = [r for r in R if r["answer_mode"] == "template"]
print("===== 套模板的，第三方也可以看一眼（不算停損）：", len(tpl), "筆")
for r in tpl:
    if r["round"] == 1:
        print("  " + r["id"] + "｜" + r["text"] + "｜回覆：" + r["reply"].replace("\n", " "))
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
