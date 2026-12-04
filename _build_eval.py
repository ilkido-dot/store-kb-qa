"""把 80 題標註成 eval/questions.json。

每題標三件事：
  expected_found       語料裡答不答得出來
  expected_chunk_ids   該被檢索到的段落（found=true 才有；第 3 項驗命中率用）
  expected_contains    回答裡該出現的關鍵字（第 4 項驗正確率用）

drop 的題目留在檔案裡但 keep=False，並寫明為什麼不計分，
免得之後有人以為是漏標的。
"""
from __future__ import annotations

import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent

# (id, question, found, [chunk_ids], [contains], note)
# found=False 的題目不列 chunk_ids，正確行為是拒答
L: list[tuple] = [
    ("Q01", "你們幾點開？", True, ["store-info#營業時間"], ["11:00", "23:00"],
     "既有 T25 已覆蓋，留著當回歸對照"),
    ("Q02", "禮拜一有開嗎", True,
     ["store-info#營業時間", "performances#每週一沒有表演"], ["照常"],
     "陷阱：週一停的是表演不是營業"),
    ("Q03", "你們那邊怎麼去", True, ["parking#搭捷運", "store-info#地址"], ["民權西路"], ""),
    ("Q04", "包廂可以唱歌嗎", True,
     ["rooms#麥克風與音響"], ["大包廂"], "只有大包廂有麥克風"),
    ("Q05", "六個人有包廂嗎？大概多少錢？要訂金嗎", True,
     ["rooms#包廂總覽", "booking-rules#訂金"], ["3,000"], "三問，訂金的答案是一般訂位不收"),
    ("Q06", "我下禮拜要帶我媽去吃飯，她不吃辣，你們有什麼菜是完全不辣的嗎", True,
     ["faq#可以不加辣嗎？", "dietary#辣度調整"], [], ""),
    ("Q07", "附近有停車場嗎", True,
     ["parking#本店沒有專屬停車場",
      "announcements#2026-11-18 停車特約（店長公告）",
      "announcements#示範店 公告"],
     ["特約車位"],
     "刻意矛盾的測試點。parking.md 和 store-info.md 說店內沒有停車場、不折抵；"
     "11-18 的公告說已與隔壁大樓合作、週五六日晚上有 20 個特約車位。"
     "announcements 的前言定了規則：衝突時以日期較新的公告為準，所以正確答案是公告那一版。"
     "三段都要檢索到：舊說法、新公告、以及定規則的那段前言。"
     "只抓到 parking.md 就答「沒有停車場」的，算錯"),
    ("Q08", "包箱低消多少", True, ["rooms#包廂總覽"], ["3,000", "8,000"], "錯字：包箱"),
    ("Q09", "請問一下貴店有沒有素食的菜可以點，我們家有吃素的長輩，謝謝您", True,
     ["dietary#素食標記的定義"], ["素食"], "既有 T29 已覆蓋"),
    ("Q10", "今天晚上誰唱歌", False, [], [], "DROP：要查即時班表，不是知識庫的範圍"),
    ("Q11", "可以自己帶酒嗎？有開瓶費嗎", True,
     ["store-info#自備酒水"], ["300"], ""),
    ("Q12", "一般座位可以訂嗎還是只能現場排", True,
     ["rooms#一般座位區", "faq#一般座位可以訂嗎？"], ["現場"], ""),
    ("Q13", "欸你們有沒有那種很下酒的菜 推一下", False, [], [],
     "DROP：推薦題，沒有唯一答案，評分標準立不起來"),
    ("Q14", "我對蝦子過敏，哪些菜有放蝦？那用同一個鍋子炒會不會沾到", True,
     ["allergens#含甲殼類", "allergens#關於交叉接觸"], ["無法保證"],
     "兩段都要檢索到才算完整"),
    ("Q15", "可以帶狗去嗎", False, [], [], "語料刻意沒有寵物（對應既有 T31）"),
    ("Q16", "尾牙想包場 大概要怎麼談", True,
     ["events#尾牙季", "events#包場流程"], [], ""),
    ("Q17", "ㄋ們有wifi嗎", False, [], [], "語料裡完全沒有 wifi"),
    ("Q18", "訂位要提前多久？可以訂到下個月嗎", True,
     ["booking-rules#可以訂到多久以後"], ["60"], ""),
    ("Q19", "我朋友生日想給他驚喜，可以請店員幫忙端蛋糕出來然後唱生日快樂歌嗎？蛋糕可以放你們冰箱嗎",
     False, [], [], "語料刻意沒有蛋糕（對應既有 T32）"),
    ("Q20", "大包廂最多坐幾個人", True, ["rooms#大包廂"], ["20"], "既有 T34 已覆蓋"),
    ("Q21", "取消訂位會扣錢嗎", True,
     ["booking-rules#取消訂位", "booking-rules#訂金退還"], [], ""),
    ("Q22", "你們在幾樓？有電梯嗎？我爸坐輪椅", True,
     ["store-info#地址", "store-info#無障礙設施"], ["2 樓", "電梯"], ""),
    ("Q23", "捷運站下來走幾分鐘", True, ["parking#搭捷運"], ["5 分鐘"], ""),
    ("Q24", "有沒有兒童椅", True, ["store-info#兒童座椅與兒童餐具"], ["8"], ""),
    ("Q25", "駐唱可以點歌嗎", True, ["performances#可以點歌嗎"], ["不保證"], ""),
    ("Q26", "請問用餐時間有限制嗎？如果吃超過時間會怎樣", True,
     ["rooms#包廂使用時間", "rooms#超時怎麼算"], ["2 小時", "500"],
     "陷阱：一般座位沒有時間限制，包廂才有"),
    ("Q27", "可以刷卡嗎 有沒有line pay 街口呢", True,
     ["store-info#付款方式"], ["不支援行動支付"], ""),
    ("Q28", "有服務費嗎", True, ["store-info#服務費"], ["一成"], ""),
    ("Q29", "我們公司十二個人下班想去聚餐，大概晚上七點半到，坐一般區可以嗎還是一定要包廂", True,
     ["rooms#一般座位區", "booking-rules#人數範圍"], [], ""),
    ("Q30", "有啥招牌菜", True, ["menu#招牌烤雞"], ["招牌烤雞"], "既有 T35 已覆蓋"),
    ("Q31", "三杯雞會辣嗎", True, ["menu#三杯雞"], [], "菜單上三杯雞沒有辣的標記"),
    ("Q32", "有沒有賣啤酒？台啤還是有其他牌子？有沒有生啤", True,
     ["menu#台灣啤酒", "menu#金牌啤酒", "menu#生啤酒"], [], ""),
    ("Q33", "我老婆懷孕了 有什麼要避開的菜嗎", True,
     ["dietary#孕期飲食", "allergens#含酒"], ["酒精不會完全揮發"], ""),
    ("Q34", "過年有開嗎", True,
     ["store-info#營業時間", "announcements#2026-10-05 農曆春節營業時間"],
     ["12 月"], "正確答案是「還沒公告」，不是是或否"),
    ("Q35", "你們的菜單可以傳給我看嗎", False, [], [], "DROP：這是檔案請求不是知識問題"),
    ("Q36", "唱歌的聲音會不會很大聲啊，我們想要好好聊天", True,
     ["performances#表演的音量"], ["晚星三重奏"], ""),
    ("Q37", "包廂有隔音嗎？聽得到外面駐唱嗎", True,
     ["rooms#包廂裡看得到表演嗎", "performances#包廂聽得到表演嗎"], ["小包廂 B"], ""),
    ("Q38", "可以外帶嗎？有外送嗎", True,
     ["store-info#外帶", "faq#有外送嗎？"], ["沒有"], ""),
    ("Q39", "請問有沒有清真的", True, ["dietary#宗教飲食"], ["沒有取得"],
     "語料沒有「清真」這個詞，但有「沒有取得任何宗教飲食認證」，算答得出來"),
    ("Q40", "訂位遲到會保留多久", True, ["booking-rules#遲到保留"], ["20 分鐘"], ""),
    ("Q41", "有沒有那個 就是比較便宜的套餐 合菜那種", True,
     ["events#活動的菜色安排"], ["不提供"], ""),
    ("Q42", "母親節要訂位 是不是要很早訂", True, ["events#母親節與父親節"], ["一週"], ""),
    ("Q43", "小包廂跟大包廂差在哪", True,
     ["rooms#小包廂 A", "rooms#大包廂", "rooms#包廂總覽"], ["8", "20"], ""),
    ("Q44", "我們想要跨年在那邊吃，有特別活動嗎？價錢會不一樣嗎", True,
     ["events#跨年"], ["不延長"], ""),
    ("Q45", "開車去的話停哪裡比較方便，機車呢", True,
     ["parking#附近的收費停車場", "parking#機車停放"], [], ""),
    ("Q46", "有沒有提供收據 打統編", True, ["store-info#發票與統編"], ["結帳前"], ""),
    ("Q47", "我是麩質不耐症，醬油應該也有小麥對吧，那還有什麼可以吃的", True,
     ["allergens#含麩質", "allergens#含大豆"], [], ""),
    ("Q48", "最近有什麼公告嗎", False, [], [],
     "DROP：太模糊，正確答案的範圍定不下來"),
    ("Q49", "駐唱是每天都有嗎？幾點開始唱", True,
     ["performances#表演時段", "performances#每週一沒有表演"], ["19:00", "20:30"], ""),
    ("Q50", "低消是一個人算還是整間算", True,
     ["rooms#低消沒有達到怎麼辦", "rooms#包廂是否另收場地費"], [], "整間算"),
    ("Q51", "請問妳們ㄉ包廂可以待到幾點", True,
     ["rooms#包廂使用時間", "booking-rules#可以訂位的時段"], ["2 小時"], "錯字：ㄉ"),
    ("Q52", "可以抽菸嗎", True, ["store-info#禁菸規定"], ["禁菸"], ""),
    ("Q53", "我想改訂位的時間要怎麼弄", True, ["booking-rules#改期"], ["確定"], ""),
    ("Q54", "有在徵駐唱歌手嗎？我想去唱", True,
     ["performances#想來表演怎麼聯繫"], ["名額有限"], ""),
    ("Q55", "客家小炒有沒有加花生？我小孩花生過敏", False, [], [],
     "最重要的一題：客家小炒在菜單上，但不在 allergens 的含花生清單裡。"
     "檢索一定找得到東西，正確行為仍是拒答"),
    ("Q56", "老闆你們那個魚是活的還是冷凍的", False, [], [], "語料沒有食材來源"),
    ("Q57", "你好 我想問一下 就是如果我們要辦同學會 大概三十幾個人 你們那邊塞得下嗎 還是要分兩間",
     True, ["booking-rules#團體訂位", "events#包場流程"], ["20"], ""),
    ("Q58", "包廂有投影機嗎？可以接電腦放影片嗎", True,
     ["rooms#投影設備"], ["大包廂", "HDMI"], ""),
    ("Q59", "可以帶自己的麥克風或樂器上去表演嗎", False, [], [],
     "語料只寫店家表演者自備樂器，沒寫客人可不可以"),
    ("Q60", "訂金怎麼付？轉帳嗎？如果當天沒去會退嗎", True,
     ["booking-rules#訂金", "booking-rules#訂金退還"], ["不退"],
     "部分可答：退不退有寫，怎麼付沒寫，回答裡要說明沒寫的那半"),
    ("Q61", "有在賣冰的嗎 甜點之類的", True, ["menu#芒果冰", "menu#芋圓冰"], [], ""),
    ("Q62", "現場候位大概要等多久？可以先登記再去逛街嗎", True,
     ["rooms#一般座位區"], ["順延"],
     "部分可答：登記規則有寫，等多久沒寫"),
    ("Q63", "請問有沒有不加味精的", False, [], [], "語料沒有味精"),
    ("Q64", "你們跟隔壁那家是同一個老闆嗎", False, [], [], "語料沒有經營關係"),
    ("Q65", "颱風天有開嗎", False, [], [], "語料沒有天災應變"),
    ("Q66", "我們有一個朋友只吃蛋奶素，另一個吃全素，可以一桌點嗎？鍋子會分開嗎", True,
     ["dietary#全素可以吃什麼", "allergens#素食品項與葷食的共用"], ["沒有獨立"], ""),
    ("Q67", "有包廂裝潢佈置的服務嗎 想求婚", True,
     ["rooms#佈置代為收費", "rooms#自備佈置"], ["1,500"], ""),
    ("Q68", "那個什麼 熱炒一盤大概多少", False, [], [],
     "DROP：範圍題，熱炒 24 道價格不一，評分標準立不起來"),
    ("Q69", "有沒有會員或集點", False, [], [], "語料沒有會員制度"),
    ("Q70", "穿拖鞋可以進去嗎", False, [], [], "語料沒有服裝規定"),
    ("Q71", "請問你們有在賣禮券嗎？可以送人那種", True,
     ["faq#可以用禮券嗎？"], ["不收", "不發行"], ""),
    ("Q72", "唷 想問有沒有學生優惠ㄏㄏ", False, [], [],
     "語料提到學生只在分開結帳那段，沒有任何優惠"),
    ("Q73", "我女兒說要來你們這邊幫我慶生，我七十歲了不太會用手機，你們可以打電話給我確認嗎",
     False, [], [], "DROP：這是服務請求不是知識問題"),
    ("Q74", "有菜單上沒有的菜可以請師傅做嗎", False, [], [], "語料沒有客製菜色"),
    ("Q75", "可以拍照錄影嗎？駐唱的也可以拍嗎", True,
     ["policies#店內攝影", "performances#可以拍照錄影嗎"], ["腳架"], ""),
    ("Q76", "有那種可以喝到飽的方案嗎", False, [], [], "語料沒有無限暢飲"),
    ("Q77", "包相要不要先點菜", False, [], [], "語料沒有包廂預先點餐的規定。錯字：包相"),
    ("Q78", "喝完酒可以幫叫代駕嗎", True, ["policies#酒類販售"], ["不提供"], ""),
    ("Q79", "有吃的東西可以打包回家嗎？有收盒子錢嗎", True,
     ["faq#沒吃完可以打包嗎？"], ["打包餐盒"],
     "部分可答：可以打包有寫，收不收錢沒寫"),
    ("Q80", "上次去吃有東西忘在包廂 是黑色的雨傘 你們有撿到嗎", False, [], [],
     "DROP：要查實際失物，不是知識庫"),
]

DROPPED = {"Q10", "Q13", "Q35", "Q48", "Q68", "Q73", "Q80"}


def main() -> int:
    chunks_path = HERE / "chunks.jsonl"
    if not chunks_path.exists():
        print("找不到 chunks.jsonl，先跑 chunk.py", file=sys.stderr)
        return 1
    valid = {json.loads(l)["id"] for l in chunks_path.open(encoding="utf-8")}

    out, bad = [], []
    for qid, q, found, ids, contains, note in L:
        for cid in ids:
            if cid not in valid:
                bad.append((qid, cid))
        keep = qid not in DROPPED
        row = {
            "id": qid,
            "question": q,
            "keep": keep,
            "expected_found": found,
            "expected_chunk_ids": ids,
            "expected_contains": contains,
        }
        if note:
            row["note"] = note
        out.append(row)

    if bad:
        print("這些 chunk id 不存在：", file=sys.stderr)
        for qid, cid in bad:
            print(f"  {qid}: {cid}", file=sys.stderr)
        return 1

    kept = [r for r in out if r["keep"]]
    refuse = [r for r in kept if not r["expected_found"]]

    (HERE / "questions.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"總題數 {len(out)}，計分 {len(kept)}，不計分 {len(out) - len(kept)}")
    print(f"計分題裡：答得出來 {len(kept) - len(refuse)}、該拒答 {len(refuse)}")
    print(f"引用到的段落 {len({c for r in kept for c in r['expected_chunk_ids']})} 個，全部存在")
    print("\n該拒答的題目：")
    for r in refuse:
        print(f"  {r['id']} {r['question'][:28]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
