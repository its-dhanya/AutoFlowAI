"""Translate the Chinese Vehicle Fleet Fault Association Dataset (CVFFAD) into English reference files.

Source: Mendeley Data, doi:10.17632/r98g7g6k5t.1 (Yu-Jun Zheng, Hangzhou Normal University).
Licence: the Mendeley page says CC BY 4.0, but the dataset's own README says CC BY-NC-SA 4.0 (non-commercial).
We follow the stricter one: raw files stay out of git (data/raw/ is gitignored); only these derived,
translated reference files are committed, with credit.

Inputs:  data/raw/chinese_fleet/{fault_events.csv, vehicle_fleet.csv}
Outputs: data/reference/fault_catalogue.csv           one row per fault type, English, mapped to our job types
         data/reference/chinese_fleet_columns.md      English data dictionary + findings

Run from the repo root:  .venv/bin/python -I data/tools/translate_chinese_fleet.py
"""
import collections
import csv
import os
import statistics

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RAW = os.path.join(ROOT, "data", "raw", "chinese_fleet")
OUT = os.path.join(ROOT, "data", "reference")

SYSTEM = {
    "动力系统": "Powertrain (engine)", "电气系统": "Electrical", "传动系统": "Transmission / driveline",
    "制动系统": "Brakes", "排放系统": "Emissions", "空调系统": "Air conditioning", "悬挂系统": "Suspension",
    "转向系统": "Steering", "行驶系统": "Running gear (wheels/tyres)", "复合故障": "Compound fault",
    "车身系统": "Body", "安全系统": "Safety systems",
}
SUBSYSTEM = {
    "启动系统": "Starting system", "怠速系统": "Idle control", "燃烧系统": "Combustion", "冷却系统": "Cooling",
    "润滑系统": "Lubrication", "离合器系统": "Clutch", "变速箱系统": "Gearbox", "液压系统": "Hydraulics",
    "平衡系统": "Brake balance", "助力系统": "Power assist", "电源系统": "Power supply (battery)",
    "网络系统": "Vehicle network (CAN)", "制冷系统": "Refrigeration", "后处理系统": "Exhaust after-treatment",
    "驻车系统": "Parking brake", "多系统": "Multiple systems", "娱乐系统": "Infotainment", "进气系统": "Air intake",
    "燃油系统": "Fuel system", "发动机本体": "Engine block", "传动轴": "Drive shaft", "差速器": "Differential",
    "电子制动": "Electronic braking (ABS)", "减震系统": "Shock absorbers", "轮胎": "Tyres",
    "充电系统": "Charging (alternator)", "压缩机": "AC compressor", "废气再循环": "Exhaust gas recirculation",
    "颗粒捕集器": "Diesel particulate filter", "被动安全": "Passive safety (airbags)", "车窗系统": "Windows",
}
# fault code -> (English name, our skill, our bay types)
FAULT = {
    "F01": ("Engine hard to start", "engine", ["general", "lift"]),
    "F02": ("Unstable engine idle", "engine", ["general", "lift"]),
    "F03": ("Engine lacks power", "engine", ["general", "lift"]),
    "F05": ("Engine overheating", "engine", ["general", "lift"]),
    "F06": ("Abnormal oil pressure", "engine", ["general", "lift"]),
    "F07": ("Clutch slipping", "engine", ["lift"]),
    "F08": ("Harsh gear shifting", "engine", ["lift"]),
    "F10": ("Reduced braking performance", "brakes", ["lift"]),
    "F11": ("Brakes pull to one side", "brakes", ["lift"]),
    "F15": ("Heavy steering", "suspension", ["lift"]),
    "F17": ("Battery fault", "electrical", ["general", "lift"]),
    "F20": ("CAN bus communication fault", "electrical", ["general", "lift"]),
    "F23": ("AC not cooling", "ac", ["general"]),
    "F24": ("Exhaust emissions over limit", "engine", ["general", "lift"]),
    "F29": ("Parking brake failure", "brakes", ["lift"]),
    "F31": ("Overheating with coolant leak", "engine", ["general", "lift"]),
    "F32": ("Coolant leak", "engine", ["general", "lift"]),
    "F33": ("In-car audio failure", "electrical", ["general"]),
    "F34": ("Turbocharger fault", "engine", ["general", "lift"]),
    "F35": ("Clogged fuel injectors", "engine", ["general", "lift"]),
    "F36": ("Cylinder wear", "engine", ["lift"]),
    "F37": ("Drive shaft noise", "suspension", ["lift"]),
    "F38": ("Differential fault", "suspension", ["lift"]),
    "F39": ("ABS fault", "brakes", ["lift"]),
    "F40": ("Suspension noise", "suspension", ["lift"]),
    "F41": ("Abnormal tyre wear", "alignment", ["alignment"]),
    "F42": ("Alternator fault", "electrical", ["general", "lift"]),
    "F43": ("Starter motor fault", "electrical", ["lift"]),
    "F44": ("AC compressor fault", "ac", ["general", "lift"]),
    "F45": ("Fuel pump fault", "engine", ["lift"]),
    "F46": ("Throttle body fault", "engine", ["general", "lift"]),
    "F47": ("EGR valve fault", "engine", ["general", "lift"]),
    "F48": ("Clogged diesel particulate filter", "engine", ["general", "lift"]),
    "F49": ("Airbag fault", "electrical", ["general"]),
    "F50": ("Power window fault", "electrical", ["general"]),
}
TOOL = {
    "DPF清洗设备": "DPF cleaning rig", "万用表": "multimeter", "专用工具": "special tool",
    "专用拆装工具": "special removal tool", "举升机": "vehicle lift", "充电机检测仪": "charging-system tester",
    "内窥镜": "borescope", "内饰拆装工具": "trim removal tool", "冷却系统压力仪": "cooling-system pressure tester",
    "制冷剂回收机": "refrigerant recovery machine", "制动液检测笔": "brake-fluid tester", "千分尺": "micrometer",
    "压力表": "pressure gauge", "喷油嘴清洗机": "injector cleaner", "四轮定位仪": "wheel aligner",
    "增压压力表": "boost gauge", "尾气分析仪": "exhaust gas analyser", "扭矩扳手": "torque wrench",
    "机油压力表": "oil pressure gauge", "标尺": "measuring rule", "气缸压力表": "compression gauge",
    "清洗剂": "cleaning agent", "温度计": "thermometer", "烟度计": "smoke meter", "燃油压力表": "fuel pressure gauge",
    "示波器": "oscilloscope", "空调压力表": "AC pressure gauge", "红外测温仪": "infrared thermometer",
    "网络分析仪": "network analyser", "蓄电池检测仪": "battery tester", "诊断仪": "diagnostic scanner",
    "转速表": "tachometer", "轮胎气压表": "tyre pressure gauge",
}
VEHICLE_TYPE = {
    "轻型货车": "Light truck", "重型卡车": "Heavy truck", "大型客车": "Large bus", "中型卡车": "Medium truck",
    "微型客车": "Minibus", "专用作业车": "Special-purpose vehicle", "乘用车": "Passenger car",
    "电动货车": "Electric cargo van",
}
FUEL = {"柴油": "Diesel", "汽油": "Petrol", "插电混动": "Plug-in hybrid", "电动": "Electric"}
SEASON = {"冬季": "Winter", "夏季": "Summer"}
EVENT_COLUMNS = {
    "event_id": "Event ID", "vehicle_id": "Vehicle ID", "model_id": "Model ID",
    "vehicle_type": "Vehicle type (Chinese; see vehicle types below)", "fuel_type": "Fuel type (Chinese)",
    "fault_code": "Fault code F01–F50", "fault_system": "Vehicle system (Chinese)",
    "fault_category": "Sub-system (Chinese)", "fault_name": "Fault name (Chinese)",
    "fault_description_raw": "Free-text fault description (Chinese)", "occurrence_date": "Date of fault",
    "mileage_at_fault": "Odometer at fault (km)", "severity": "Severity 1–5", "difficulty": "Repair difficulty 1–5",
    "common_mileage": "Mileage at which this fault typically appears (km)", "typical_season": "Typical season",
    "required_tool": "Tools needed (Chinese, ';'-separated)", "is_compound": "1 if several faults together",
    "related_faults": "Related fault codes", "vehicle_age_at_fault": "Vehicle age at fault (years)",
    "temperature_celsius": "Sensor temperature (°C)", "pressure_kpa": "Sensor pressure (kPa)",
    "engine_rpm": "Engine speed (rpm)", "temp_trend_1h": "Temperature trend, last hour",
    "temp_trend_24h": "Temperature trend, last 24 h", "pressure_trend_1h": "Pressure trend, last hour",
    "rpm_variance": "Engine speed variance", "mileage_ratio": "Mileage / typical fault mileage",
    "age_mileage_interaction": "Age × mileage feature", "seasonal_risk_score": "Seasonal risk score",
    "system_degradation_index": "System wear index", "owner_type": "Type of fleet owner (Chinese)",
    "primary_route": "Main route type (Chinese)",
}


def main():
    rows = list(csv.DictReader(open(os.path.join(RAW, "fault_events.csv"), encoding="utf-8-sig")))
    os.makedirs(OUT, exist_ok=True)
    by = collections.defaultdict(list)
    for r in rows:
        by[r["fault_code"]].append(r)
    missing = sorted({r["fault_system"] for r in rows} - set(SYSTEM)) + sorted({r["fault_category"] for r in rows} - set(SUBSYSTEM)) \
        + sorted(set(by) - set(FAULT))
    assert not missing, f"untranslated values: {missing}"

    with open(os.path.join(OUT, "fault_catalogue.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["fault_code", "system", "subsystem", "fault", "our_skill", "our_bay_types", "events",
                    "avg_difficulty_1to5", "avg_severity_1to5", "typical_mileage_km", "typical_season", "tools",
                    "fault_zh"])
        for code in sorted(by):
            g = by[code]
            name, skill, bays = FAULT[code]
            tools = collections.Counter(r["required_tool"] for r in g).most_common(1)[0][0]
            w.writerow([code, SYSTEM[g[0]["fault_system"]], SUBSYSTEM[g[0]["fault_category"]], name, skill,
                        "|".join(bays), len(g),
                        round(statistics.mean(int(r["difficulty"]) for r in g), 2),
                        round(statistics.mean(int(r["severity"]) for r in g), 2),
                        collections.Counter(r["common_mileage"] for r in g).most_common(1)[0][0],
                        SEASON[collections.Counter(r["typical_season"] for r in g).most_common(1)[0][0]],
                        "; ".join(TOOL[t] for t in tools.split(";") if t), g[0]["fault_name"]])

    counts = [len(g) for g in by.values()]
    vt = collections.Counter(VEHICLE_TYPE[r["vehicle_type"]] for r in rows)
    fu = collections.Counter(FUEL[r["fuel_type"]] for r in rows)
    sk = collections.Counter(FAULT[r["fault_code"]][1] for r in rows)
    with open(os.path.join(OUT, "chinese_fleet_columns.md"), "w", encoding="utf-8") as f:
        f.write("# Chinese Vehicle Fleet Fault Dataset (CVFFAD): English reference\n\n")
        f.write("Source: Mendeley Data, doi:10.17632/r98g7g6k5t.1 (Yu-Jun Zheng, Hangzhou Normal University). "
                "Translated and summarised by team Ctrl + Her; raw data not redistributed.\n\n")
        f.write("Generated by `data/tools/translate_chinese_fleet.py`.\n\n## Findings\n\n")
        f.write(f"- {len(rows):,} fault events, {len(by)} fault types, "
                f"{min(r['occurrence_date'] for r in rows)} to {max(r['occurrence_date'] for r in rows)}.\n")
        f.write(f"- **Every fault type occurs {min(counts)}–{max(counts)} times.** Real repair data is heavily "
                "skewed, so this flat distribution indicates the events are synthetic, even though the Mendeley "
                "page calls them real-world records. Do not use it for job-mix frequencies.\n")
        f.write("- Licence conflict: Mendeley page says CC BY 4.0, the dataset README says CC BY-NC-SA 4.0 "
                "(non-commercial). We follow the stricter one.\n")
        f.write("- Vehicles are mostly commercial: " + ", ".join(f"{k} {v:,}" for k, v in vt.most_common()) + ".\n")
        f.write("- Fuel: " + ", ".join(f"{k} {v:,}" for k, v in fu.most_common()) + ".\n")
        f.write("- Mapped to our job skills: " + ", ".join(f"{k} {v:,}" for k, v in sk.most_common()) + ".\n\n")
        f.write("**Useful for:** a translated catalogue of realistic fault types, their system, relative "
                "difficulty and the tools/bay they need (`fault_catalogue.csv`).\n\n")
        f.write("## fault_events.csv columns\n\n| Column | Meaning |\n|---|---|\n")
        for k, v in EVENT_COLUMNS.items():
            f.write(f"| `{k}` | {v} |\n")
        f.write("\n## Vehicle types\n\n| Chinese | English |\n|---|---|\n")
        for k, v in VEHICLE_TYPE.items():
            f.write(f"| {k} | {v} |\n")
        f.write("\n## Systems\n\n| Chinese | English |\n|---|---|\n")
        for k, v in SYSTEM.items():
            f.write(f"| {k} | {v} |\n")
        f.write("\n## Tools\n\n| Chinese | English |\n|---|---|\n")
        for k, v in TOOL.items():
            f.write(f"| {k} | {v} |\n")
    print("wrote", OUT)




def _fault_zh():
    rows = csv.DictReader(open(os.path.join(RAW, "fault_events.csv"), encoding="utf-8-sig"))
    return {r["fault_code"]: r["fault_name"] for r in rows}


def translate_tables():
    """Write fully English copies of fault_events.csv and vehicle_fleet.csv to data/translated/.
    Fails loudly if any Chinese text is left untranslated."""
    import re
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import zh_en as V
    zh = re.compile(r"[一-鿿]")
    out_dir = os.path.join(ROOT, "data", "translated")
    os.makedirs(out_dir, exist_ok=True)
    tools = lambda s: "; ".join(TOOL[t] for t in s.split(";") if t)
    ZH_TO_CODE = {v: k for k, v in _fault_zh().items()}
    ev_map = {"vehicle_type": VEHICLE_TYPE.get, "fuel_type": FUEL.get, "fault_system": SYSTEM.get,
              "fault_category": SUBSYSTEM.get, "fault_name": lambda s: FAULT[ZH_TO_CODE[s]][0],
              "fault_description_raw": V.description, "typical_season": SEASON.get, "required_tool": tools,
              "owner_type": V.OWNER_EVENTS.get, "primary_route": V.ROUTE.get}
    fl_map = {"vehicle_name": V.vehicle_name, "vehicle_type": VEHICLE_TYPE.get, "fuel_type": FUEL.get,
              "vehicle_status": V.STATUS.get, "owner_type": V.OWNER_FLEET.get,
              "primary_scenario": V.SCENARIO.get, "insurance_type": V.INSURANCE.get}
    for name, mapping in (("fault_events.csv", ev_map), ("vehicle_fleet.csv", fl_map)):
        rows = list(csv.DictReader(open(os.path.join(RAW, name), encoding="utf-8-sig")))
        for r in rows:
            for col, fn in mapping.items():
                if r[col]:
                    r[col] = fn(r[col])
            left = [c for c, v in r.items() if v and zh.search(str(v))]
            assert not left, f"{name}: untranslated Chinese in {left} of {r}"
        with open(os.path.join(out_dir, name.replace(".csv", "_en.csv")), "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader(); w.writerows(rows)
        print("wrote", name.replace(".csv", "_en.csv"), len(rows), "rows")


if __name__ == "__main__":
    main()
    translate_tables()
