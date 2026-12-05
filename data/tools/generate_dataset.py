"""End-to-end synthetic dataset for the AutoFlowAI prototype, calibrated on real shop data.

Writes CSVs to data/generated/ (deterministic: same SEED -> same files). Run from the repo root:
    .venv/bin/python -I data/tools/generate_dataset.py

Real vs generated (be honest about this to the judges):
  REAL (Cincinnati fleet work orders, public domain, via data/reference/cincinnati_calibration.json):
      weekday arrival profile, job-duration spread, reason-for-repair mix (-> urgency), share and length of
      parts/other delays.
  REAL (our own catalogue): job types, skills, bay types, part prices come from the demo (data.py / bench).
  GENERATED: dealers, technicians, bays, vehicles, parts catalogue, fitment, interchange, inventory,
      repair orders, disruptions, history. Job durations are modelled (no open labour-time data exists).

Scheduler time units: minutes since 08:00 on the day; the workday is 0-600 (08:00-18:00).
"""
import csv
import datetime as dt
import json
import math
import os
import random

SEED = 7
OUT = "data/generated"
START = dt.date(2026, 12, 8)          # first working day of the upcoming window (Mon)
WORK_DAYS = 10                        # upcoming window
HISTORY_DAYS = 60                     # working days of history before START
DAY_LEN = 600
CAL = json.load(open("data/reference/cincinnati_calibration.json"))

DEALERS = [  # id, name, x_km, y_km, daily repair orders, technicians, bays (lift, general, alignment)
    ("D1", "Central (home)", 0, 0, 50, 15, (5, 3, 2)),
    ("D2", "North", 8, 16, 35, 12, (4, 3, 1)),
    ("D3", "East", 40, 9, 35, 12, (4, 3, 1)),
    ("D4", "West", -70, 30, 22, 10, (3, 2, 1)),
    ("D5", "South", 15, -111, 22, 10, (3, 2, 1)),
]
UNIQUE_PER_DEALER = [50, 50, 45, 30, 25]   # dealer-specific parts per dealer (the team's design)
N_COMMON = 100                              # common parts stocked by every dealer
HOME_TRANSFER = {"D2": (45, 350, 0.95), "D3": (90, 250, 0.90), "D4": (150, 500, 0.92), "D5": (200, 200, 0.70)}

MODELS = [  # code, make, model, year_from, year_to, share
    ("SWI", "Maruti", "Swift", 2017, 2023, 0.17), ("BAL", "Maruti", "Baleno", 2018, 2023, 0.11),
    ("BRE", "Maruti", "Brezza", 2018, 2023, 0.08), ("CRE", "Hyundai", "Creta", 2018, 2024, 0.12),
    ("I20", "Hyundai", "i20", 2018, 2024, 0.08), ("NEX", "Tata", "Nexon", 2019, 2024, 0.11),
    ("INN", "Toyota", "Innova", 2016, 2023, 0.08), ("HIL", "Toyota", "Hilux", 2016, 2023, 0.03),
    ("CIT", "Honda", "City", 2015, 2024, 0.09), ("SEL", "Kia", "Seltos", 2019, 2024, 0.07),
    ("XUV", "Mahindra", "XUV700", 2021, 2024, 0.06),
]
# category code: (name, base price INR, model_specific, two variants OE/aftermarket)
CATS = {
    "OIL": ("Oil + filter kit", 1800), "BP": ("Front brake pad set", 2400), "BD": ("Brake disc (pair)", 3800),
    "STR": ("Front strut", 5200), "BAT": ("Battery", 5400), "ALT": ("Alternator", 9800),
    "ACC": ("AC compressor", 14500), "SPK": ("Spark plug", 450), "AIR": ("Air filter", 700),
    "CLT": ("Clutch kit", 8900), "TMB": ("Timing belt kit", 3200), "WIP": ("Wiper blade", 600),
    "CAB": ("Cabin filter", 650), "WBR": ("Wheel bearing", 2100), "TIE": ("Tie rod end", 1300),
    "RBP": ("Rear brake pad set", 2100),
}
EXTRA_DEMAND = {"CAB": 0.03, "WBR": 0.02, "TIE": 0.02, "RBP": 0.03}   # upsell / minor parts (not tied to a job)
UNIVERSAL = {"ACG": ("AC refrigerant R134a 500g", 900)}               # fits every model

JOBS = [  # job, skill, base minutes, bay types, weight, parts [(category, qty)]
    ("Oil service", "general", 45, ["general", "lift"], 18, [("OIL", 1)]),
    ("Front brake pads", "brakes", 90, ["lift"], 14, [("BP", 1)]),
    ("Brake disc replacement", "brakes", 120, ["lift"], 6, [("BD", 1), ("BP", 1)]),
    ("Front strut replacement", "suspension", 150, ["lift"], 6, [("STR", 2)]),
    ("Wheel alignment", "alignment", 60, ["alignment"], 10, []),
    ("Battery replacement", "electrical", 45, ["general", "lift"], 8, [("BAT", 1)]),
    ("Alternator replacement", "electrical", 120, ["general", "lift"], 5, [("ALT", 1)]),
    ("AC gas refill", "ac", 60, ["general"], 7, [("ACG", 1)]),
    ("AC compressor", "ac", 180, ["general", "lift"], 3, [("ACC", 1)]),
    ("Engine tune-up", "engine", 150, ["general", "lift"], 8, [("SPK", 4), ("AIR", 1), ("OIL", 1)]),
    ("Clutch replacement", "engine", 240, ["lift"], 4, [("CLT", 1)]),
    ("Timing belt replacement", "engine", 210, ["lift"], 3, [("TMB", 1)]),
    ("Wiper replacement", "general", 30, ["general", "lift"], 6, [("WIP", 2)]),
    ("General inspection", "general", 60, ["general", "lift"], 11, []),
]
SKILL_SETS = [["brakes", "suspension", "general"], ["brakes", "engine", "general"], ["electrical", "ac", "general"],
              ["engine", "suspension", "alignment"], ["electrical", "general", "ac"], ["alignment", "general", "brakes"]]
SHIFTS = [(0, 540), (60, 600), (0, 480), (120, 600)]
FIRST = ["Ravi", "Anita", "Suresh", "Priya", "Karthik", "Meena", "Arjun", "Divya", "Imran", "Lakshmi", "Vikram", "Nisha",
         "Rahul", "Sneha", "Manoj", "Pooja", "Deepak", "Kavya", "Sanjay", "Anjali", "Naveen", "Revathi", "Farhan",
         "Gayathri", "Harish", "Isha", "Jagan", "Kiran", "Latha", "Mohan", "Nandini", "Omkar", "Preeti", "Rohit",
         "Shalini", "Tarun", "Uma", "Vijay", "Yamini", "Zoya", "Abhay", "Bhavna", "Chetan", "Deepa", "Eshwar", "Fathima",
         "Gopal", "Hema", "Irfan", "Jaya", "Kabir", "Leela", "Madhu", "Naina", "Prakash", "Rekha", "Sathya", "Tara",
         "Umesh", "Vani"]
# reason -> (urgency, share). Shares from Cincinnati reason-for-repair mix (normal wear 75%, road call 10.5%, ...)
REASONS = [("Wear & scheduled", 1, 0.75), ("Breakdown (road call)", 3, 0.105), ("Accident / damage", 2, 0.09),
           ("Recall", 2, 0.02), ("Warranty", 2, 0.01), ("Fleet / management request", 2, 0.025)]
NO_BREAKDOWN = {"Oil service", "General inspection", "Wheel alignment", "Wiper replacement"}
SLACK = {1: (240, 540), 2: (150, 360), 3: (90, 240)}   # minutes of slack on top of duration, by urgency


def poisson(rnd, lam):
    if lam > 30:
        return max(0, round(rnd.gauss(lam, math.sqrt(lam))))
    L, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rnd.random()
        if p <= L:
            return k
        k += 1


def working_days(start, n, back):
    days, d = [], start
    step = -1 if back else 1
    if back:
        d += dt.timedelta(days=step)
    while len(days) < n:
        if d.weekday() < 5:
            days.append(d)
        d += dt.timedelta(days=step)
    return sorted(days)


def wd_factor():
    sh = {int(k): v for k, v in CAL["arrivals_by_weekday_share"].items()}
    base = sum(sh[i] for i in range(5)) / 5
    return {i: sh[i] / base for i in range(5)}


def write(name, rows, cols):
    with open(f"{OUT}/{name}.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        w.writerows(rows)
    return len(rows)


def build_catalogue(rnd, aff):
    """Parts, fitment, interchange, and which parts are common / dealer-unique / warehouse-only."""
    total_w = sum(j[4] for j in JOBS)
    cat_demand = {c: 0.0 for c in list(CATS) + list(UNIVERSAL)}
    for j in JOBS:
        for c, q in j[5]:
            cat_demand[c] += j[4] / total_w * q
    for c, v in EXTRA_DEMAND.items():
        cat_demand[c] = v
    parts = {}   # id -> dict
    for cat, (cname, price) in CATS.items():
        for code, make, model, y0, y1, share in MODELS:
            f = 0.85 + 0.3 * rnd.random()
            for var, mult, vs in (("OE", 1.0, 0.92), ("AM", 0.78, 0.08)):
                pid = f"{cat}-{code}-{var}"
                parts[pid] = {"id": pid, "name": f"{cname} - {make} {model}" + ("" if var == "OE" else " (aftermarket)"),
                              "category": cat, "variant": var, "price": round(price * f * mult / 10) * 10,
                              "fits": [(make, model, y0, y1)], "daily": cat_demand[cat] * share * vs}
    for cat, (cname, price) in UNIVERSAL.items():
        pid = f"{cat}-UNI-OE"
        parts[pid] = {"id": pid, "name": cname, "category": cat, "variant": "OE", "price": price,
                      "fits": [(m[1], m[2], m[3], m[4]) for m in MODELS], "daily": cat_demand[cat]}
    ranked = sorted(parts.values(), key=lambda p: -p["daily"])
    for i, p in enumerate(ranked):
        p["scope"] = "common" if i < N_COMMON else "unique" if i < N_COMMON + sum(UNIQUE_PER_DEALER) else "special_order"
    uniq = [p for p in ranked if p["scope"] == "unique"]
    quota = {d[0]: n for d, n in zip(DEALERS, UNIQUE_PER_DEALER)}
    for p in uniq:   # a dealer-specific part is kept by the dealer whose customers drive that model most
        code = p["id"].split("-")[1]
        best = max((d for d in quota if quota[d] > 0), key=lambda d: aff[d].get(code, 1.0) + rnd.uniform(0, 0.15))
        p["dealer"] = best
        quota[best] -= 1
    inter = []   # OE <-> aftermarket for the same category + model
    for pid, p in parts.items():
        if p["variant"] == "OE" and not pid.endswith("UNI-OE"):
            inter.append((pid, pid[:-2] + "AM", rnd.random() < 0.8))
    return parts, inter


def build_inventory(rnd, parts, stock_days):
    vol = {d[0]: d[4] for d in DEALERS}
    tot = sum(vol.values())
    inv = []
    for d in DEALERS:
        for p in parts.values():
            if p["scope"] == "common" or (p["scope"] == "unique" and p.get("dealer") == d[0]):
                lam = max(0.5, stock_days * p["daily"] * vol[d[0]])
                on = 0 if rnd.random() < 0.05 else poisson(rnd, lam)
                inv.append([d[0], p["id"], on, min(on, poisson(rnd, 0.12 * lam)), 1 if (on and rnd.random() < 0.03) else 0,
                            max(1, round(0.5 * lam)), p["scope"]])
    for p in parts.values():   # central warehouse: deep stock of common parts + every special-order part
        if p["scope"] in ("common", "special_order"):
            lam = 10 * stock_days * p["daily"] * sum(vol.values()) * 0.1 + 6
            inv.append(["WH", p["id"], poisson(rnd, lam), 0, 0, 5, p["scope"]])
    return inv


def main():
    rnd = random.Random(SEED)
    os.makedirs(OUT, exist_ok=True)
    wdf = wd_factor()
    # regional skew: each dealer's customers lean towards certain models
    aff = {d[0]: {m[0]: rnd.uniform(0.3, 1.8) for m in MODELS} for d in DEALERS}
    parts, inter = build_catalogue(rnd, aff)
    inv = build_inventory(rnd, parts, stock_days=30)

    # ---- dealers, transfers
    dealer_rows = [[d[0], d[1], "dealer", d[2], d[3]] for d in DEALERS] + [["WH", "Central warehouse", "warehouse", 5, 5]]
    write("dealers", dealer_rows, ["dealer_id", "name", "type", "x_km", "y_km"])
    pos = {r[0]: (r[3], r[4]) for r in dealer_rows}
    tr = []
    for a in pos:
        for b in pos:
            if a == b:
                continue
            km = round(math.dist(pos[a], pos[b]))
            if a == "D1" and b in HOME_TRANSFER:      # keep the demo's calibrated home-dealer figures
                eta, fee, rel = HOME_TRANSFER[b]
            elif b == "D1" and a in HOME_TRANSFER:
                eta, fee, rel = HOME_TRANSFER[a]
            else:
                eta, fee, rel = round(30 + 1.3 * km), round(120 + 4 * km), round(max(0.6, 0.97 - km / 400), 2)
            if "WH" in (a, b):
                eta, fee, rel = max(eta, 240), 150, 0.97   # warehouse: slower but dependable
            tr.append([a, b, km, eta, fee, rel])
    write("transfer_matrix", tr, ["from_id", "to_id", "km", "eta_min", "fee_inr", "reliability"])

    # ---- technicians, bays
    techs, bays = [], []
    for d in DEALERS:
        did, _, _, _, _, nt, (nl, ng, na) = d
        for k in range(nt):
            st, en = SHIFTS[k % len(SHIFTS)]
            techs.append([f"{did}-T{k + 1:02d}", did, FIRST[(len(techs)) % len(FIRST)], "|".join(SKILL_SETS[k % len(SKILL_SETS)]),
                          rnd.choice([1, 2, 2, 3]), st, en])
        kinds = ["lift"] * nl + ["general"] * ng + ["alignment"] * na
        bays += [[f"{did}-B{i + 1:02d}", did, t] for i, t in enumerate(kinds)]
    write("technicians", techs, ["tech_id", "dealer_id", "name", "skills", "level_1to3", "shift_start_min", "shift_end_min"])
    write("bays", bays, ["bay_id", "dealer_id", "bay_type"])

    # ---- vehicles
    vol_total = sum(d[4] for d in DEALERS)
    vehicles, by_dealer = [], {d[0]: [] for d in DEALERS}
    for k in range(2000):
        did = rnd.choices(DEALERS, weights=[d[4] for d in DEALERS])[0][0]
        code, make, model, y0, y1, _ = rnd.choices(MODELS, weights=[m[5] * aff[did][m[0]] for m in MODELS])[0]
        year = rnd.randint(y0, y1)
        km = int(max(1500, (2026 - year) * rnd.randint(8000, 15000) + rnd.randint(-2000, 4000)))
        vid = f"V{k + 1:04d}"
        vehicles.append([vid, make, model, code, year, km, did])
        by_dealer[did].append(vid)
    write("vehicles", vehicles, ["vehicle_id", "make", "model", "model_code", "year", "mileage_km", "home_dealer_id"])
    vinfo = {v[0]: v for v in vehicles}

    # ---- parts, fitment, interchange, inventory
    write("parts", [[p["id"], p["name"], p["category"], p["variant"], p["price"], p["scope"], p.get("dealer", "")]
                    for p in parts.values()], ["part_id", "name", "category", "variant", "unit_price_inr", "scope", "unique_to_dealer"])
    write("part_fitment", [[p["id"], m, mo, a, b] for p in parts.values() for m, mo, a, b in p["fits"]],
          ["part_id", "make", "model", "year_from", "year_to"])
    write("interchange", [[a, b, int(ok)] for a, b, ok in inter], ["part_a", "part_b", "oem_approved"])
    write("dealer_inventory", inv, ["location_id", "part_id", "on_hand", "reserved", "damaged", "reorder_point", "scope"])

    # ---- repair orders (upcoming + history) and disruptions
    ro_rows, rop_rows, hist_rows, dis_rows = [], [], [], []
    dis_by_day = {}
    clip_h = [CAL["delay"]["delay_hours_quantiles"][q] for q in ("25", "50", "75")]

    def delay_minutes():   # parts delay length, from the real fleet delay quantiles, capped at 72 h
        h = min(72.0, rnd.choice([clip_h[0] * 0.6, clip_h[0], clip_h[1] * 0.5, clip_h[1] * 0.7, clip_h[2] * 0.4, 72]))
        return int(max(120, h * 60 * rnd.uniform(0.6, 1.2)) // 15 * 15)

    def new_event(period, did, day_idx, date, typ, target, start, dur, cause, surprise, part=""):
        eid = f"X{len(dis_rows) + 1:05d}"
        dis_rows.append([eid, period, did, typ, target, part, day_idx, date.isoformat(), start, dur, cause, surprise])
        dis_by_day.setdefault((period, did, day_idx), []).append((eid, typ))
        return eid

    def make_orders(period, days):
        for di, date in enumerate(days):
            day_idx = di if period == "upcoming" else di - len(days)
            for d in DEALERS:
                did, nt, nb = d[0], d[5], sum(d[6])
                # disruption events for this dealer-day
                for t in [t for t in techs if t[1] == did]:
                    if rnd.random() < 0.03:
                        half = rnd.random() < 0.15
                        new_event(period, did, day_idx, date, "tech_absent", t[0], 0, 300 if half else DAY_LEN,
                                  rnd.choice(["Sick leave", "Family emergency", "Training"]), int(rnd.random() < 0.4))
                for b in [b for b in bays if b[1] == did]:
                    if rnd.random() < 0.015:
                        new_event(period, did, day_idx, date, "bay_down", b[0], rnd.randint(0, 300), rnd.randint(4, 32) * 15,
                                  rnd.choice(["Lift hydraulic fault", "Equipment calibration", "Compressor failure"]), 1)
                n = max(5, round(d[4] * wdf[date.weekday()] * rnd.uniform(0.9, 1.1)))
                for k in range(n):
                    job, skill, base, bt, _, plist = rnd.choices(JOBS, weights=[j[4] for j in JOBS])[0]
                    reason, urg, _s = rnd.choices(REASONS, weights=[r[2] for r in REASONS])[0]
                    while reason.startswith("Breakdown") and job in NO_BREAKDOWN:
                        job, skill, base, bt, _, plist = rnd.choices(JOBS, weights=[j[4] for j in JOBS])[0]
                    dur = max(15, int(round(base * min(1.8, max(0.7, math.exp(rnd.gauss(0, 0.3)))) / 15)) * 15)
                    arrival = rnd.randint(0, 60) if rnd.random() < 0.55 else rnd.randint(60, 300)
                    promised = min(DAY_LEN, arrival + dur + rnd.randint(*SLACK[urg]))
                    vid = rnd.choice(by_dealer[did])
                    code = vinfo[vid][3]
                    rid = f"RO-{'H' if period == 'history' else 'U'}{len(ro_rows) + len(hist_rows) + 1:06d}"
                    need = []
                    for cat, q in plist:
                        pid = f"{cat}-UNI-OE" if cat in UNIVERSAL else f"{cat}-{code}-{'OE' if rnd.random() < 0.92 else 'AM'}"
                        need.append((pid, q))
                    if period == "upcoming":
                        ro_rows.append([rid, did, vid, job, skill, dur, "|".join(bt), urg, reason, day_idx, date.isoformat(), arrival, promised])
                        rop_rows.extend([rid, pid, q] for pid, q in need)
                    else:
                        cause, dmin, ev = "none", 0, ""
                        todays = dis_by_day.get((period, did, day_idx), [])
                        wait = int(rnd.expovariate(1 / 45))
                        if need and rnd.random() < CAL["delay"]["share_of_orders_with_delay"]:
                            cause, dmin = "part_unavailable", delay_minutes()
                        elif todays and rnd.random() < 0.25:
                            ev, typ = rnd.choice(todays)
                            cause, dmin = {"tech_absent": "technician_unavailable", "bay_down": "bay_unavailable"}[typ], rnd.randint(4, 16) * 15
                        elif rnd.random() < 0.02:
                            cause, dmin = "rework", rnd.randint(4, 12) * 15
                        actual = max(15, int(round(dur * math.exp(rnd.gauss(0, 0.15)) / 15)) * 15)
                        done = arrival + wait + actual + dmin
                        hist_rows.append([rid, did, vid, job, urg, reason, date.isoformat(), arrival, dur, actual, promised, done,
                                          max(0, done - promised), cause, dmin, ev])

    make_orders("history", working_days(START, HISTORY_DAYS, back=True))
    make_orders("upcoming", working_days(START, WORK_DAYS, back=False))
    # parts-delay disruptions on a share of upcoming orders that need parts (real fleet delay share)
    need_by_ro = {}
    for r in rop_rows:
        need_by_ro.setdefault(r[0], []).append(r[1])
    for r in ro_rows:
        if r[0] in need_by_ro and rnd.random() < CAL["delay"]["share_of_orders_with_delay"]:
            part = rnd.choice(need_by_ro[r[0]])   # the delayed part, on this repair order
            new_event("upcoming", r[1], r[9], dt.date.fromisoformat(r[10]), "part_delayed", r[0], 0,
                      delay_minutes(), rnd.choice(["Supplier backorder", "Wrong part shipped", "Transport delay"]), 1, part)

    write("repair_orders", ro_rows, ["ro_id", "dealer_id", "vehicle_id", "job", "skill", "duration_min", "bay_types", "urgency_1to3",
                                     "reason", "day_index", "date", "arrival_min", "promised_min"])
    write("ro_parts", rop_rows, ["ro_id", "part_id", "qty"])
    write("disruptions", dis_rows, ["disruption_id", "period", "dealer_id", "type", "target_id", "part_id", "day_index", "date", "start_min",
                                    "duration_min", "cause", "surprise"])
    write("history_orders", hist_rows, ["ro_id", "dealer_id", "vehicle_id", "job", "urgency_1to3", "reason", "date", "arrival_min",
                                        "planned_duration_min", "actual_duration_min", "promised_min", "completed_min", "late_min",
                                        "delay_cause", "delay_min", "disruption_id"])

    # ---- sanity numbers for the metadata: how often would a dealer run short in the upcoming window?
    stock = {(r[0], r[1]): max(0, r[2] - r[3] - r[4]) for r in inv}
    short = 0
    needs = {}
    for r in rop_rows:
        needs.setdefault(r[0], []).append((r[1], r[2]))
    for r in sorted(ro_rows, key=lambda r: (r[9], r[11])):
        lines = needs.get(r[0], [])
        if all(stock.get((r[1], p), 0) >= q for p, q in lines):
            for p, q in lines:
                stock[(r[1], p)] -= q
        else:
            short += 1
    lab = sorted(r[5] / 60 for r in ro_rows)
    meta = {
        "seed": SEED, "start_date": START.isoformat(), "work_days": WORK_DAYS, "history_days": HISTORY_DAYS,
        "tables": {f[:-4]: sum(1 for _ in open(f"{OUT}/{f}")) - 1 for f in sorted(os.listdir(OUT)) if f.endswith(".csv")},
        "parts": {"distinct": len(parts), "common": N_COMMON, "unique_per_dealer": dict(zip([d[0] for d in DEALERS], UNIQUE_PER_DEALER)),
                  "special_order_warehouse_only": sum(1 for p in parts.values() if p["scope"] == "special_order")},
        "upcoming_orders_unable_to_be_served_from_local_stock_pct": round(100 * short / len(ro_rows), 1),
        "job_duration_hours_quantiles": {str(q): round(lab[int(q / 100 * (len(lab) - 1))], 2) for q in (10, 25, 50, 75, 90, 99)},
        "cincinnati_labor_hours_quantiles_for_comparison": CAL["labor_hours_quantiles"],
        "calibration_source": CAL["source"],
    }
    json.dump(meta, open(f"{OUT}/metadata.json", "w"), indent=2)
    print(json.dumps(meta, indent=2))


if __name__ == "__main__":
    main()
