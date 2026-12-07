"""Where recovery and sourcing get their data from.

    demo     the 10-order hand-built day in data.py (tests and the scripted walkthrough)
    dataset  one dealer-day of the synthetic dataset, read from data/generated/*.csv
    db       the same dealer-day read from PostgreSQL (Bhasvati's tables), plus any live orders the
             simulator has added for that day

The default is AUTOFLOW_DATA if set, else "db" when a database is configured, else "dataset". If the database
cannot be reached the dataset CSVs are used instead (they hold the same rows), and the reason is reported.

All three are turned into the same in-memory shapes, so shortage detection, sourcing, the scheduler and the Z3
checks run unchanged. Times are minutes since 08:00 on the chosen day.
"""
import logging
import os
from pathlib import Path

from . import data

try:   # read .env before deciding the default source (the DB module also loads it, but later)
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)
except ImportError:
    pass

log = logging.getLogger(__name__)

TABLES = ("dealers", "technicians", "bays", "vehicles", "parts", "part_fitment", "interchange",
          "dealer_inventory", "transfer_matrix", "repair_orders", "ro_parts", "disruptions")

# What is loaded right now; /api/source reports it.
ACTIVE = {"source": "demo", "dealer": data.HOME, "day": 0, "date": None, "fallback_reason": None,
          "repair_orders": None}


def _flag(v):
    return str(v).strip().lower() in ("1", "true")


def db_configured():
    database_url = os.getenv("DATABASE_URL")
    if database_url:
        from sqlalchemy.engine import make_url
        from sqlalchemy.exc import ArgumentError

        try:
            backend = make_url(database_url).get_backend_name()
        except (ArgumentError, ValueError):
            return False
        return backend in {"postgresql", "sqlite"}

    required = ("INSTANCE_CONNECTION_NAME", "DB_NAME", "DB_USER", "DB_PASSWORD")
    if any(not (os.getenv(name) or "").strip() for name in required):
        return False
    return (os.getenv("DB_IP_TYPE", "PUBLIC").strip().upper() in {"PUBLIC", "PRIVATE"})


def default_source():
    s = os.getenv("AUTOFLOW_DATA")
    if s:
        return s
    return "db" if db_configured() else "dataset"


def default_day():
    return int(os.getenv("AUTOFLOW_DAY", "0"))


# ---- reading rows -----------------------------------------------------------------------------------------------

def rows_from_csv():
    from data.tools.load_dataset import load
    return load()


def _plain(row):
    return {k: v for k, v in dict(row).items()}


def rows_from_db(dealer, day, session=None, ro_ids_only=False):
    """The tables recovery needs, as lists of dicts keyed like the CSV headers. Repair orders (and their part
    lines) are limited to one dealer-day, which is also where the simulator writes its live orders."""
    from sqlalchemy import select
    from .db.connection import get_session_factory
    from .db.models import RepairOrder, RepairOrderPart
    from .db.base import Base

    own = session is None
    session = session or get_session_factory()()
    try:
        ros = [_plain(r) for r in session.execute(
            select(RepairOrder.__table__).where(RepairOrder.dealer_id == dealer, RepairOrder.day_index == day)
            .order_by(RepairOrder.arrival_min, RepairOrder.ro_id)).mappings()]
        ids = [r["ro_id"] for r in ros]
        lines = [_plain(r) for r in session.execute(
            select(RepairOrderPart.__table__).where(RepairOrderPart.ro_id.in_(ids))).mappings()] if ids else []
        if ro_ids_only:
            return {"repair_orders": ros, "ro_parts": lines}
        out = {"repair_orders": ros, "ro_parts": lines}
        # Read only the columns the database has, so a database still on an older schema (e.g. before
        # disruptions.part_id) works: recovery needs only the columns every version has. One query for all
        # tables: Cloud SQL is a network round trip away (~0.4 s each).
        have = {}
        if session.get_bind().dialect.name == "postgresql":
            from sqlalchemy import text
            for t, c in session.execute(text(
                    "SELECT table_name, column_name FROM information_schema.columns "
                    "WHERE table_schema = current_schema()")):
                have.setdefault(t, set()).add(c)
        for name in TABLES:
            if name in out:
                continue
            table = Base.metadata.tables[name]
            cols = [c for c in table.columns if name not in have or c.name in have[name]]
            q = select(*cols)
            if name == "vehicles":      # only the cars on today's orders
                q = q.where(table.c.vehicle_id.in_({r["vehicle_id"] for r in ros} or {""}))
            out[name] = [_plain(r) for r in session.execute(q).mappings()]
        return out
    finally:
        if own:
            session.close()


# ---- building the in-memory model ------------------------------------------------------------------------------

def catalog(ds, home=data.HOME):
    """The network-wide reference data: dealers, routes to home, parts with fitment, interchange, reorder points."""
    dealers = {d["dealer_id"]: {"name": d["name"], "type": d.get("type", "dealer")} for d in ds["dealers"]}
    transfer = {t["from_id"]: {"eta": int(t["eta_min"]), "fee": int(t["fee_inr"]), "rel": float(t["reliability"]),
                               "km": int(t["km"])}
                for t in ds["transfer_matrix"] if t["to_id"] == home and t["from_id"] != home}
    fits = {}
    for f in ds["part_fitment"]:
        fits.setdefault(f["part_id"], []).append((f["make"], f["model"], int(f["year_from"]), int(f["year_to"])))
    parts = {p["part_id"]: {"name": p["name"], "price": int(p["unit_price_inr"]), "category": p.get("category"),
                            "fits": fits.get(p["part_id"], [])} for p in ds["parts"]}
    interchange = [(i["part_a"], i["part_b"], _flag(i["oem_approved"])) for i in ds["interchange"]]
    reorder = {r["part_id"]: int(r["reorder_point"]) for r in ds["dealer_inventory"] if r["location_id"] == home}
    return {"home": home, "dealers": dealers, "transfer": transfer, "parts": parts, "interchange": interchange, "reorder": reorder}


def _techs(ds, dealer, day):
    """Technicians with their shift for the day; absences announced in advance (surprise = 0) are cut out, as a
    planner would. Surprise absences, bay breakdowns and part delays are left for live replanning."""
    off = {}
    for e in ds["disruptions"]:
        if (e["period"] == "upcoming" and e["dealer_id"] == dealer and e["type"] == "tech_absent"
                and not _flag(e["surprise"]) and int(e["day_index"]) == day):
            a = int(e["start_min"])
            off.setdefault(e["target_id"], []).append((a, a + int(e["duration_min"])))
    techs = {}
    for t in ds["technicians"]:
        if t["dealer_id"] != dealer:
            continue
        a, b = int(t["shift_start_min"]), int(t["shift_end_min"])
        tech = {"name": t["name"], "skills": t["skills"].split("|"), "start": a, "end": b}
        if t["tech_id"] in off:
            sh, x0 = [], a
            for x, y in sorted(off[t["tech_id"]]):
                if x > x0:
                    sh.append((x0, min(b, x)))
                x0 = max(x0, y)
            if b > x0:
                sh.append((x0, b))
            tech["shifts"] = sh
            tech["absent"] = sorted(off[t["tech_id"]])
        techs[t["tech_id"]] = tech
    return techs


def repair_orders(ros_rows, line_rows, vehicles):
    lines = {}
    for l in sorted(line_rows, key=lambda l: (l["ro_id"], l["part_id"])):
        lines.setdefault(l["ro_id"], []).append({"part": l["part_id"], "qty": int(l["qty"])})
    out = []
    for r in sorted(ros_rows, key=lambda r: (int(r["arrival_min"]), r["ro_id"])):
        v = vehicles.get(r["vehicle_id"], {})
        out.append({"id": r["ro_id"], "customer": f"Vehicle {r['vehicle_id']}",
                    "vehicle": {"id": r["vehicle_id"], "make": v.get("make", "?"), "model": v.get("model", "?"),
                                "year": int(v.get("year") or 0)},
                    "job": r["job"], "parts": lines.get(r["ro_id"], []), "duration": int(r["duration_min"]),
                    "skill": r["skill"], "bay_types": r["bay_types"].split("|"), "promised": int(r["promised_min"]),
                    "urgency": int(r["urgency_1to3"]), "arrival": int(r["arrival_min"]), "reason": r.get("reason"),
                    "live": str(r["ro_id"]).startswith("LIVE-")})
    return out


def state(ds, dealer, day):
    """A fresh orchestrator state for one dealer-day."""
    vehicles = {v["vehicle_id"]: v for v in ds["vehicles"]}
    ros_rows = [r for r in ds["repair_orders"] if r["dealer_id"] == dealer and int(r["day_index"]) == day]
    ids = {r["ro_id"] for r in ros_rows}
    ros = repair_orders(ros_rows, [l for l in ds["ro_parts"] if l["ro_id"] in ids], vehicles)
    bays = {b["bay_id"]: {"name": b["bay_id"].split("-")[-1], "type": b["bay_type"]}
            for b in ds["bays"] if b["dealer_id"] == dealer}
    inv = {(r["location_id"], r["part_id"]): {"on_hand": int(r["on_hand"]), "reserved": int(r["reserved"]),
                                              "damaged": int(r["damaged"])} for r in ds["dealer_inventory"]}
    dates = sorted({str(r["date"]) for r in ros_rows})
    return {"ros": ros, "techs": _techs(ds, dealer, day), "bays": bays, "inv": inv, "delays": {},
            "approved": None, "schedule": None, "events": [], "history": []}, (dates[0] if dates else None)


# ---- switching ---------------------------------------------------------------------------------------------------

def load(source=None, day=None, dealer=data.HOME):
    """Install a data source into data.py's tables and return a fresh state for it."""
    source = source or default_source()
    day = default_day() if day is None else int(day)
    if source not in ("demo", "dataset", "db"):
        raise ValueError(f"unknown data source '{source}' (use demo, dataset or db)")
    if source == "demo":
        dealer = data.DEMO_HOME
    fallback = None
    if source == "demo":
        data.install(None)
        st, date = data.demo_seed(), None
    else:
        ds = None
        if source == "db":
            try:
                ds = rows_from_db(dealer, day)
            except Exception as exc:   # no credentials, network down, schema not migrated ...
                log.warning("Database unavailable for recovery, using the dataset CSVs instead: %s", exc)
                fallback = f"database unavailable ({type(exc).__name__}); using data/generated CSVs"
        if ds is None:
            ds = rows_from_csv()
        st, date = state(ds, dealer, day)
        if not st["ros"]:      # checked before anything is swapped, so a refused switch leaves the current day intact
            raise ValueError(f"no repair orders for {dealer} on day {day}")
        data.install(catalog(ds, dealer))
    ACTIVE.update(source=source if not fallback else "dataset", requested=source, dealer=dealer, day=day,
                  date=date, fallback_reason=fallback, repair_orders=len(st["ros"]))
    return st


def new_live_orders(known_ids):
    """Repair orders the simulator has written for the active dealer-day since `known_ids` were loaded.
    Empty unless the active source is the database."""
    if ACTIVE.get("source") != "db":
        return []
    from sqlalchemy import select
    from .db.connection import get_session_factory
    from .db.models import Vehicle
    session = get_session_factory()()
    try:
        got = rows_from_db(ACTIVE["dealer"], ACTIVE["day"], session=session, ro_ids_only=True)
        fresh = [r for r in got["repair_orders"] if r["ro_id"] not in known_ids]
        if not fresh:
            return []
        vids = {r["vehicle_id"] for r in fresh}
        vehicles = {v["vehicle_id"]: _plain(v) for v in session.execute(
            select(Vehicle.__table__).where(Vehicle.vehicle_id.in_(vids))).mappings()}
        ids = {r["ro_id"] for r in fresh}
        return repair_orders(fresh, [l for l in got["ro_parts"] if l["ro_id"] in ids], vehicles)
    finally:
        session.close()
