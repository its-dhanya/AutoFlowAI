"""Synthetic seed data for the legacy in-memory demo workflow.

All times are minutes since 08:00 on the demo day. PostgreSQL-backed read APIs
use the SQLAlchemy models and repositories instead of this module.
"""
import copy

HOME = "D1"
DEMO_HOME = HOME
DAY_END = 600  # 18:00

DEALERS = {
    "D1": {"name": "Central (home)"},
    "D2": {"name": "North"},
    "D3": {"name": "East"},
    "D4": {"name": "West"},
    "D5": {"name": "South"},
}
# Inter-dealer transfer to HOME: ETA minutes (incl. handling), flat fee per shipment, reliability, km
TRANSFER = {
    "D2": {"eta": 45, "fee": 350, "rel": 0.95, "km": 18},
    "D3": {"eta": 90, "fee": 250, "rel": 0.90, "km": 41},
    "D4": {"eta": 150, "fee": 500, "rel": 0.92, "km": 76},
    "D5": {"eta": 200, "fee": 200, "rel": 0.70, "km": 112},
}

# fits: (make, model, year_from, year_to)
PARTS = {
    "BP-100": {"name": "Front brake pad set", "price": 2400, "fits": [("Maruti", "Swift", 2017, 2022), ("Maruti", "Baleno", 2018, 2022)]},
    "BP-101": {"name": "Front brake pad set (OE-equivalent)", "price": 2900, "fits": [("Maruti", "Swift", 2017, 2022), ("Maruti", "Baleno", 2018, 2022)]},
    "BP-102": {"name": "Front brake pad set (Swift only)", "price": 2300, "fits": [("Maruti", "Swift", 2017, 2022)]},
    "BP-200": {"name": "Front brake pad set (Hilux)", "price": 3100, "fits": [("Toyota", "Hilux", 2016, 2023)]},
    "ALT-200": {"name": "Alternator 90A", "price": 9800, "fits": [("Hyundai", "Creta", 2018, 2023)]},
    "ALT-201": {"name": "Alternator 90A (aftermarket)", "price": 8200, "fits": [("Hyundai", "Creta", 2018, 2023)]},
    "STR-310": {"name": "Front strut", "price": 5200, "fits": [("Hyundai", "Creta", 2018, 2023)]},
    "AC-410": {"name": "AC compressor", "price": 14500, "fits": [("Toyota", "Innova", 2016, 2022)]},
    "SP-500": {"name": "Spark plug", "price": 450, "fits": [("Tata", "Nexon", 2019, 2023)]},
    "CL-600": {"name": "Clutch kit", "price": 8900, "fits": [("Maruti", "Swift", 2017, 2022)]},
    "BAT-700": {"name": "Battery 45Ah", "price": 5400, "fits": [("Tata", "Nexon", 2019, 2023)]},
    "OIL-1": {"name": "Oil + filter kit", "price": 1800, "fits": [("Honda", "City", 2015, 2024)]},
}
# (part_a, part_b, approved) - symmetric. Fitment must STILL pass for the target vehicle.
INTERCHANGE = [
    ("BP-100", "BP-101", True),
    ("BP-100", "BP-102", True),
    ("ALT-200", "ALT-201", False),  # not OEM-approved -> never offered
]

# (dealer, part) -> on_hand / reserved / damaged
_INV = {
    ("D1", "BP-100"): (1, 1, 0), ("D1", "ALT-200"): (0, 0, 0),
    ("D1", "STR-310"): (2, 0, 0), ("D1", "AC-410"): (1, 0, 0), ("D1", "SP-500"): (12, 4, 0),
    ("D1", "CL-600"): (1, 0, 0), ("D1", "BAT-700"): (3, 1, 0), ("D1", "OIL-1"): (6, 0, 0),
    ("D2", "BP-100"): (1, 0, 0), ("D2", "BP-102"): (3, 0, 0), ("D2", "ALT-200"): (1, 0, 0),
    ("D3", "BP-100"): (2, 1, 1),  # nothing actually available (reserved + damaged)
    ("D3", "ALT-200"): (2, 0, 0), ("D3", "BP-200"): (4, 0, 0),
    ("D4", "BP-101"): (4, 0, 0), ("D4", "ALT-201"): (3, 0, 0), ("D4", "ALT-200"): (1, 1, 0),
    ("D5", "BP-100"): (1, 0, 0), ("D5", "ALT-200"): (1, 0, 0),
}
REORDER = {"BP-100": 3, "ALT-200": 1, "SP-500": 8, "BAT-700": 2, "OIL-1": 4}

TECHS = {
    "T1": {"name": "Ravi",   "skills": ["brakes", "suspension", "general"], "start": 0, "end": 540},
    "T2": {"name": "Anita",  "skills": ["brakes", "engine", "general"], "start": 0, "end": 540},
    "T3": {"name": "Suresh", "skills": ["electrical", "ac", "general"], "start": 0, "end": 600},
    "T4": {"name": "Meera",  "skills": ["engine", "suspension", "alignment"], "start": 60, "end": 600},
    "T5": {"name": "Imran",  "skills": ["electrical", "general", "ac"], "start": 120, "end": 600},
    "T6": {"name": "Priya",  "skills": ["alignment", "general", "brakes"], "start": 0, "end": 480},
}
BAYS = {
    "B1": {"name": "Bay 1", "type": "lift"},
    "B2": {"name": "Bay 2", "type": "lift"},
    "B3": {"name": "Bay 3", "type": "alignment"},
    "B4": {"name": "Bay 4", "type": "general"},
    "B5": {"name": "Bay 5", "type": "general"},
}

def _ro(id, cust, make, model, year, job, parts, dur, skill, bays, promised, urg):
    return {"id": f"RO-{id}", "customer": cust, "vehicle": {"make": make, "model": model, "year": year},
            "job": job, "parts": [{"part": p, "qty": q} for p, q in parts], "duration": dur,
            "skill": skill, "bay_types": bays, "promised": promised, "urgency": urg}

ROS = [
    _ro(1001, "A. Rao", "Honda", "City", 2021, "Oil service", [("OIL-1", 1)], 45, "general", ["general", "lift"], 180, 1),
    _ro(1002, "K. Iyer", "Hyundai", "Creta", 2020, "Front strut replacement", [("STR-310", 2)], 150, "suspension", ["lift"], 330, 2),
    _ro(1003, "S. Khan", "Maruti", "Swift", 2019, "Front brake pads", [("BP-100", 1)], 90, "brakes", ["lift"], 200, 3),
    _ro(1004, "M. Das", "Toyota", "Innova", 2018, "AC compressor", [("AC-410", 1)], 180, "ac", ["general", "lift"], 540, 1),
    _ro(1005, "P. Nair", "Hyundai", "Creta", 2020, "Alternator replacement", [("ALT-200", 1)], 120, "electrical", ["general", "lift"], 200, 2),
    _ro(1006, "R. Menon", "Maruti", "Baleno", 2020, "Front brake pads", [("BP-100", 1)], 90, "brakes", ["lift"], 260, 2),
    _ro(1007, "T. Joshi", "Honda", "City", 2021, "Wheel alignment", [], 60, "alignment", ["alignment"], 240, 1),
    _ro(1008, "V. Shah", "Tata", "Nexon", 2021, "Engine tune-up", [("SP-500", 4)], 150, "engine", ["general", "lift"], 480, 1),
    _ro(1009, "L. Fernandes", "Maruti", "Swift", 2019, "Clutch replacement", [("CL-600", 1)], 240, "engine", ["lift"], 420, 2),
    _ro(1010, "D. Bose", "Tata", "Nexon", 2021, "Battery replacement", [("BAT-700", 1)], 75, "electrical", ["general", "lift"], 200, 2),
]

_DEMO = copy.deepcopy({"home": HOME, "dealers": DEALERS, "transfer": TRANSFER, "parts": PARTS, "interchange": INTERCHANGE,
                       "reorder": REORDER})


def install(cat):
    """Replace the reference tables' contents (in place) and the dealer being planned (HOME: the one parts are
    transferred to). None restores the demo."""
    global HOME
    cat = copy.deepcopy(_DEMO) if cat is None else cat
    HOME = cat.get("home", _DEMO["home"])
    for table, key in ((DEALERS, "dealers"), (TRANSFER, "transfer"), (PARTS, "parts"), (REORDER, "reorder")):
        table.clear()
        table.update(cat[key])
    INTERCHANGE[:] = cat["interchange"]


def demo_seed():
    inv = {k: {"on_hand": v[0], "reserved": v[1], "damaged": v[2]} for k, v in _INV.items()}
    return {
        "ros": copy.deepcopy(ROS), "techs": copy.deepcopy(TECHS), "bays": copy.deepcopy(BAYS),
        "inv": inv, "delays": {}, "approved": None, "schedule": None,
        "events": [], "history": [],
    }


seed = demo_seed
