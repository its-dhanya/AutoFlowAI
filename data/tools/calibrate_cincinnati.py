"""Pull aggregate statistics from Cincinnati's public-domain fleet work orders (Light Car Shop) so the
synthetic generator is calibrated on real shop behaviour. Writes data/reference/cincinnati_calibration.json.
Source: https://data.cincinnati-oh.gov/resource/2a8x-bxjm  (public domain). Needs network; run rarely."""
import json, math, statistics, urllib.parse, urllib.request
B = "https://data.cincinnati-oh.gov/resource/2a8x-bxjm.json"
SHOP = "loc_work_order_loc_name='LIGHT CAR SHOP' AND labor_hours>0 AND work_order_yr>='2016' AND work_order_yr<='2022'"


def q(query):
    url = B + "?" + urllib.parse.urlencode({"$query": query})
    with urllib.request.urlopen(url, timeout=60) as r:
        return json.load(r)


def main():
    out = {"source": "Cincinnati Fleet Preventative Maintenance & Repair Work Orders, Light Car Shop, 2016-2022 (public domain)"}
    out["orders"] = int(q(f"SELECT count(*) AS n WHERE {SHOP}")[0]["n"])
    rows = q(f"SELECT datetime_open, labor_hours, delay_hours, job_type, reas_for_repair_desc WHERE {SHOP} LIMIT 60000")
    import datetime as dt
    dow = {}
    for r in rows:
        if r.get("datetime_open"):
            k = dt.date.fromisoformat(r["datetime_open"][:10]).weekday()   # 0=Monday
            dow[k] = dow.get(k, 0) + 1
    out["arrivals_by_weekday_share"] = {str(k): round(v / sum(dow.values()), 4) for k, v in sorted(dow.items())}
    lab = sorted(float(r["labor_hours"]) for r in rows)
    out["labor_hours_quantiles"] = {str(p): round(lab[int(p / 100 * (len(lab) - 1))], 2) for p in (5, 10, 25, 50, 75, 90, 95, 99)}
    logs = [math.log(x) for x in lab if x > 0]
    out["labor_hours_lognormal"] = {"median": round(math.exp(statistics.median(logs)), 3), "sigma": round(statistics.pstdev(logs), 3)}
    d = [float(r.get("delay_hours", 0) or 0) for r in rows]
    pos = sorted(x for x in d if x > 0)
    out["delay"] = {"share_of_orders_with_delay": round(len(pos) / len(rows), 4),
                    "delay_hours_quantiles": {str(p): round(pos[int(p / 100 * (len(pos) - 1))], 2) for p in (25, 50, 75, 90)} if pos else {}}
    for key in ("job_type", "reas_for_repair_desc"):
        c = {}
        for r in rows:
            c[r.get(key, "")] = c.get(r.get(key, ""), 0) + 1
        out[key + "_share"] = {k: round(v / len(rows), 4) for k, v in sorted(c.items(), key=lambda kv: -kv[1])[:10]}
    json.dump(out, open("data/reference/cincinnati_calibration.json", "w"), indent=2)
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
