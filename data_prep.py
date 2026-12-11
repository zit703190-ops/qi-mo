# -*- coding: utf-8 -*-
"""
data_prep.py — 苗栗綠行通：資料整理工具
------------------------------------------------------------
用途（在自己電腦上執行，不會跑在網頁上）：
  1. 建立苗栗縣 18 鄉鎮市中心座標，計算任兩地的「預估公路距離」
  2. 整理各運具碳排放係數（kg CO2e / 人公里）
  3. 匯出：
       routes_data.json     鄉鎮距離 + 係數（給網頁讀取用）
       emission_factors.csv 係數表（可用 Excel 開啟，放簡報或報告）

執行：
    python data_prep.py

⚠️ 重要：
  - 距離為「AI 估計 / 座標換算」的參考值，不是 Google Maps 實測值。
  - 係數請對照環境部《2024 版淨零綠生活行動指引》（2022 年數據）核對。
"""

import csv
import json
import math
from itertools import combinations

# ============================================================
# 一、基本參數
# ============================================================
WEEKS_PER_YEAR = 52     # 一年以 52 週計算
CIRCUITY_FACTOR = 1.3   # 道路曲折係數：公路距離 ≈ 直線距離 × 1.3

GUIDE_SOURCE = "環境部《2024 版淨零綠生活行動指引》（2022 年數據）"

# ============================================================
# 二、運具碳排放係數（kg CO2e / 人公里，運具使用階段）
# ============================================================
# value 為 None 代表「尚未填寫」。請到你的網站
#「個人碳排計算 → 運具係數一覽」抄上數字（單位：kg CO2e／人公里）。
EMISSION_FACTORS = {
    "car_gasoline": {"name": "自用燃油小客車", "value": 0.104,  # 已查到（新聞引述環境部指引），仍建議對照官方 PDF
                     "source": GUIDE_SOURCE},
    "car_electric": {"name": "自用電動小客車", "value": None,   # TODO：從網站係數表抄入
                     "source": GUIDE_SOURCE},
    "moto_gasoline": {"name": "燃油機車",     "value": None,    # TODO
                      "source": GUIDE_SOURCE},
    "moto_electric": {"name": "電動機車",     "value": None,    # TODO
                      "source": GUIDE_SOURCE},
    "bus_city_diesel": {"name": "燃油市區公車", "value": None,  # TODO
                        "source": GUIDE_SOURCE},
    "bus_city_electric": {"name": "電動市區公車", "value": None,  # TODO
                          "source": GUIDE_SOURCE},
    "bus_intercity": {"name": "燃油公路客運", "value": None,    # TODO
                      "source": GUIDE_SOURCE},
    # 步行與自行車：指引的使用階段係數列為 0（不代表整個生命週期無排放）
    "walk": {"name": "步行",   "value": 0.0, "source": GUIDE_SOURCE},
    "bike": {"name": "自行車", "value": 0.0, "source": GUIDE_SOURCE},
}

# ============================================================
# 三、苗栗縣 18 鄉鎮市中心座標（緯度, 經度）— 近似值，請自行核對
# ============================================================
TOWNS = [
    {"name": "苗栗市", "lat": 24.5602, "lng": 120.8214},
    {"name": "頭份市", "lat": 24.6870, "lng": 120.9100},
    {"name": "竹南鎮", "lat": 24.6857, "lng": 120.8760},
    {"name": "後龍鎮", "lat": 24.6150, "lng": 120.7890},
    {"name": "通霄鎮", "lat": 24.4890, "lng": 120.6770},
    {"name": "苑裡鎮", "lat": 24.4410, "lng": 120.6490},
    {"name": "卓蘭鎮", "lat": 24.3140, "lng": 120.8240},
    {"name": "造橋鄉", "lat": 24.6380, "lng": 120.8630},
    {"name": "西湖鄉", "lat": 24.5800, "lng": 120.7500},
    {"name": "頭屋鄉", "lat": 24.5750, "lng": 120.8980},
    {"name": "公館鄉", "lat": 24.4990, "lng": 120.8200},
    {"name": "大湖鄉", "lat": 24.4190, "lng": 120.8640},
    {"name": "泰安鄉", "lat": 24.4400, "lng": 120.9800},
    {"name": "銅鑼鄉", "lat": 24.4890, "lng": 120.7860},
    {"name": "三義鄉", "lat": 24.4120, "lng": 120.7700},
    {"name": "南庄鄉", "lat": 24.5970, "lng": 121.0000},
    {"name": "獅潭鄉", "lat": 24.5350, "lng": 120.9300},
    {"name": "三灣鄉", "lat": 24.6530, "lng": 120.9500},
]

# ============================================================
# 四、山線重點路線的距離（公里，單程）：AI 估計值
# ============================================================
# 若之後用 Google Maps 查到實測值，直接改數字，並把 SOURCE_LABEL 改成「Google Maps」。
KEY_ROUTE_KM = {
    ("苗栗市", "公館鄉"): 8,
    ("苗栗市", "大湖鄉"): 25,
    ("苗栗市", "頭份市"): 17,
    ("苗栗市", "竹南鎮"): 19,
    ("公館鄉", "大湖鄉"): 15,
    ("公館鄉", "頭份市"): 25,
    ("公館鄉", "竹南鎮"): 24,
    ("大湖鄉", "頭份市"): 40,
    ("大湖鄉", "竹南鎮"): 40,
    ("頭份市", "竹南鎮"): 5,
}
KEY_SOURCE_LABEL = "AI 估計"
EST_SOURCE_LABEL = "座標 × 曲折係數估算"


def haversine_km(a, b):
    """用經緯度算兩點直線距離（公里）。"""
    r = 6371.0
    la1, lo1, la2, lo2 = map(math.radians, (a["lat"], a["lng"], b["lat"], b["lng"]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def build_routes():
    """產生 18 取 2 = 153 組路線。"""
    names = {t["name"] for t in TOWNS}
    for a, b in KEY_ROUTE_KM:  # 檢查名稱有沒有打錯
        if a not in names or b not in names:
            raise ValueError(f"KEY_ROUTE_KM 內有未知鄉鎮：{a}、{b}")

    routes = []
    for ta, tb in combinations(TOWNS, 2):
        a, b = ta["name"], tb["name"]
        key = KEY_ROUTE_KM.get((a, b)) or KEY_ROUTE_KM.get((b, a))
        if key is not None:
            km, src = float(key), KEY_SOURCE_LABEL
        else:
            km, src = round(haversine_km(ta, tb) * CIRCUITY_FACTOR, 1), EST_SOURCE_LABEL
        routes.append({"from": a, "to": b, "distance_km": km, "source": src})
    return routes


def annual_emission(one_way_km, per_week, weeks, factor):
    """年度排放 = 單程公里 × 2（往返）× 每週往返次數 × 年使用週數 × 係數。"""
    return one_way_km * 2 * per_week * weeks * factor


def check_factors():
    """檢查係數有沒有漏填，漏填就警告。"""
    missing = [v["name"] for v in EMISSION_FACTORS.values() if v["value"] is None]
    if missing:
        print("⚠️ 以下運具的係數尚未填寫（請到網站係數表抄入）：")
        for name in missing:
            print("   -", name)
    return missing


def export_files(routes):
    data = {
        "meta": {
            "project": "苗栗綠行通",
            "weeks_per_year": WEEKS_PER_YEAR,
            "circuity_factor": CIRCUITY_FACTOR,
            "note": "距離為估算參考值；係數請以環境部官方指引為準。",
        },
        "towns": TOWNS,
        "emission_factors": EMISSION_FACTORS,
        "routes": routes,
    }
    with open("routes_data.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    # utf-8-sig：讓 Excel 直接開啟中文不會亂碼
    with open("emission_factors.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["運具", "係數（kg CO2e／人公里）", "資料來源"])
        for v in EMISSION_FACTORS.values():
            w.writerow([v["name"], "" if v["value"] is None else v["value"], v["source"]])


def main():
    routes = build_routes()
    missing = check_factors()
    export_files(routes)

    n_key = sum(1 for r in routes if r["source"] == KEY_SOURCE_LABEL)
    print(f"✅ routes_data.json：{len(routes)} 組路線（AI 估計 {n_key} 組、座標估算 {len(routes) - n_key} 組）")
    print("✅ emission_factors.csv 已輸出")

    # 示範：苗栗市 → 公館鄉，每週 5 天、52 週，燃油小客車的年排放
    demo = next(r for r in routes if {r["from"], r["to"]} == {"苗栗市", "公館鄉"})
    car = EMISSION_FACTORS["car_gasoline"]["value"]
    kg = annual_emission(demo["distance_km"], 5, WEEKS_PER_YEAR, car)
    print(f"📌 示範：苗栗市↔公館鄉 {demo['distance_km']} 公里，開燃油小客車一年約 {kg:.1f} kg CO2e")
    if missing:
        print("   （其餘運具待填係數後才能比較）")


if __name__ == "__main__":
    main()
