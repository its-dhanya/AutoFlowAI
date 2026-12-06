"""Module G: the recovery assistant.

An LLM answers questions by calling the functions below, which read the live planner state (orders, shortages,
approved plan, inventory, schedule). Every number the assistant states has to come from a tool result: the system
prompt says so, and each reply returns the tool calls it made so the UI can show them. The tools never change the
state; "what if" questions are run on a copy.

Without an API key the same tools are driven by a small keyword router ("offline mode"), so the page still works
and says so.
"""
import copy
import json
import os
import re

from . import data, orchestrator as O, shortage, sourcing, scheduler, kpi
from .data import DEALERS, PARTS, INTERCHANGE, REORDER
from .parts import avail

# Which language model answers. Anthropic by default; Gemini (free tier) or any OpenAI-compatible service
# (Groq, OpenRouter, ...) through LLM_PROVIDER + LLM_API_KEY. See .env.example.
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
DEFAULT_MODELS = {"anthropic": "claude-sonnet-5-5", "gemini": "gemini-flash-lite-latest", "openai": "gpt-4o-mini"}


def provider():
    """'anthropic' | 'gemini' | 'openai' (any OpenAI-compatible URL) | None when no key is set."""
    p = (os.getenv("LLM_PROVIDER") or "").strip().lower()
    if p in ("gemini", "google"):
        return "gemini" if (os.getenv("LLM_API_KEY") or os.getenv("GEMINI_API_KEY")) else None
    if p in ("openai", "openai-compatible", "groq", "openrouter"):
        return "openai" if os.getenv("LLM_API_KEY") else None
    if p in ("", "anthropic"):
        if os.getenv("ANTHROPIC_API_KEY"):
            return "anthropic"
        if not p and os.getenv("GEMINI_API_KEY"):
            return "gemini"
    return None


def model_name():
    return os.getenv("ASSISTANT_MODEL") or DEFAULT_MODELS.get(provider() or "anthropic")


MODEL = model_name()    # for display only; read again on each call
MAX_STEPS = 6


def _clock(m):
    if m is None:
        return None
    t = 8 * 60 + int(round(m))
    return f"{t // 60 % 24:02d}:{t % 60:02d}"


def _ro(s, ro_id):
    ro = next((r for r in s["ros"] if r["id"].lower() == str(ro_id).lower()), None)
    if ro is None:
        raise ValueError(f"No repair order '{ro_id}' on today's floor. Use list_blocked_orders or get_order to see ids.")
    return ro


def _schedule(s):
    return s["schedule"] or O.current_schedule()[0]["schedule"]


def _slot(entry):
    if not entry:
        return None
    if entry.get("deferred"):
        return {"scheduled": False, "reason": entry.get("label") or entry.get("reason")}
    return {"scheduled": True, "tech": entry["tech"], "bay": entry["bay"], "start": _clock(entry["start"]),
            "end": _clock(entry["end"]), "minutes_late": entry["late"]}


def _line(l):
    return {"dealer": l["dealer"], "dealer_name": DEALERS[l["dealer"]]["name"], "part": l["part"], "qty": l["qty"],
            "arrives_after_min": l["eta"], "unit_price_inr": l["unit_price"], "fee_inr": l["fee"],
            "reliability": l["rel"]}


# ---- tools ----------------------------------------------------------------------------------------------------

def list_blocked_orders():
    s = O.STATE
    det = shortage.detect(s)
    by = {r["id"]: r for r in s["ros"]}
    plan_ready = (s["approved"] or {}).get("ready", {})
    out = []
    for ro_id in det["blocked"]:
        r = by[ro_id]
        out.append({"ro": ro_id, "job": r["job"], "urgency": r["urgency"], "promised": _clock(r["promised"]),
                    "missing_parts": [{"part": l["part"], "short_by": l["short"]} for l in det["per_ro"][ro_id] if l["short"]],
                    "parts_expected": _clock(plan_ready.get(ro_id)) if s["approved"] else None,
                    "slot_in_current_plan": _slot(_schedule(s).get(ro_id))})
    return {"dealer": data.HOME, "orders_today": len(s["ros"]), "blocked_count": len(out),
            "recovery_plan_approved": bool(s["approved"]), "blocked": out}


def get_order(ro_id):
    s = O.STATE
    r = _ro(s, ro_id)
    det = shortage.detect(s)
    return {"ro": r["id"], "job": r["job"], "vehicle": r["vehicle"], "skill_needed": r["skill"],
            "bay_types": r["bay_types"], "duration_min": r["duration"], "urgency": r["urgency"],
            "car_arrives": _clock(r.get("arrival", 0)), "promised": _clock(r["promised"]),
            "parts": det["per_ro"][r["id"]], "blocked_by_parts": r["id"] in det["blocked"],
            "slot_in_current_plan": _slot(_schedule(s).get(r["id"]))}


def why_source(ro_id=None, part=None):
    s = O.STATE
    if s["approved"]:
        results, basis = s["approved"]["sourcing"], f"approved '{s['approved']['policy']}' plan"
    elif s.get("proposals"):
        results, basis = s["proposals"]["plans"]["balanced"]["sourcing"], "proposed Best trade-off plan (not yet approved)"
    else:
        raise ValueError("No recovery plan exists yet. Generate one in the Recovery Center first.")
    if ro_id:
        _ro(s, ro_id)
    hits = []
    for r in results:
        if part and r["part"].lower() != part.lower():
            continue
        if ro_id and not any(a["ro"].lower() == ro_id.lower() for a in r.get("alloc", [])):
            continue
        if not r["feasible"]:
            hits.append({"part": r["part"], "feasible": False, "reason": r["reason"]})
            continue
        hits.append({"part": r["part"], "needed": r["need"], "chosen": [_line(l) for l in r["lines"]],
                     "for_orders": [{"ro": a["ro"], "arrives_after_min": a["eta"], "from": a["dealer"]} for a in r["alloc"]],
                     "weights": r["weights"], "metrics": r["metrics"],
                     "rejected": r["rejected"][:8],
                     "next_best_combinations": r["alternatives"]})
    if not hits:
        raise ValueError("That order or part has no sourced parts in the plan (its parts are in local stock).")
    return {"basis": basis, "sourcing": hits}


def sourcing_options(ro_id):
    s = O.STATE
    r = _ro(s, ro_id)
    det = shortage.detect(s)
    groups = [g for g in det["groups"] if any(x["ro"] == r["id"] for x in g["ros"])]
    if not groups:
        raise ValueError(f"{r['id']} is not waiting on any part, so there is nothing to source.")
    out = []
    for g in groups:
        options = {}
        for policy in sourcing.POLICIES:
            res = sourcing.source_group(s, g, policy)
            if not res["feasible"]:
                options[policy] = {"feasible": False, "reason": res["reason"]}
                continue
            mine = [a for a in res["alloc"] if a["ro"] == r["id"]]
            options[policy] = {"lines": [_line(l) for l in res["lines"]], "total_cost_inr": res["metrics"]["cost"],
                               "last_unit_after_min": res["metrics"]["max_eta"],
                               "this_order_can_start": _clock(max([x["eta"] for x in mine] + [r.get("arrival", 0)]))}
        feasible = {p: o for p, o in options.items() if o.get("lines")}
        out.append({"part": g["part"], "short_by": next(x["short"] for x in g["ros"] if x["ro"] == r["id"]),
                    "options": options,
                    "earliest_for_this_order": min(feasible, key=lambda p: (feasible[p]["this_order_can_start"],
                                                                            feasible[p]["total_cost_inr"])) if feasible else None})
    return {"ro": r["id"], "promised": _clock(r["promised"]), "parts": out}


def technicians_for_order(ro_id):
    s = O.STATE
    r = _ro(s, ro_id)
    sched = _schedule(s)
    out = []
    for tid, t in s["techs"].items():
        if r["skill"] not in t["skills"]:
            continue
        wins = scheduler.shifts(t)
        jobs = sorted(((v["start"], v["end"], k) for k, v in sched.items()
                       if not v["deferred"] and v["tech"] == tid), key=lambda x: x[0])
        busy = sum(e - b for b, e, _ in jobs)
        out.append({"tech": tid, "name": t["name"], "skills": t["skills"],
                    "shifts": [[_clock(a), _clock(b)] for a, b in wins],
                    "booked_jobs": [{"ro": k, "from": _clock(b), "to": _clock(e)} for b, e, k in jobs],
                    "booked_min": busy, "shift_min": sum(b - a for a, b in wins)})
    assigned = (sched.get(r["id"]) or {}).get("tech")
    return {"ro": r["id"], "skill_needed": r["skill"], "assigned_in_current_plan": assigned,
            "qualified_technicians": out}


def network_stock(part_id):
    s = O.STATE
    pid = next((p for p in PARTS if p.lower() == str(part_id).lower()), None)
    if pid is None:
        raise ValueError(f"Unknown part '{part_id}'.")
    rows = [{"location": loc, "name": DEALERS.get(loc, {}).get("name"), "available": avail(s["inv"], loc, pid),
             "on_hand": v["on_hand"], "reserved": v["reserved"], "damaged": v["damaged"]}
            for (loc, p), v in sorted(s["inv"].items()) if p == pid]
    alts = [{"part": b if a == pid else a, "oem_approved": ok} for a, b, ok in INTERCHANGE if pid in (a, b)]
    return {"part": pid, "name": PARTS[pid]["name"], "unit_price_inr": PARTS[pid]["price"], "home": data.HOME,
            "reorder_level_at_home": REORDER.get(pid), "stock": rows, "interchangeable_with": alts}


def get_kpis():
    s = O.STATE
    base = O.baseline()
    cur, ready, det = O.current_schedule()
    now = s["approved"]["kpis"] if s["approved"] else None
    keep = ("repair_orders", "scheduled", "on_time", "late_orders", "weighted_lateness", "avg_parts_wait_min",
            "avg_turnaround_min", "tech_utilization_pct", "bay_utilization_pct", "sourcing_cost", "recovery_time_ms")
    pick = lambda k: {x: k[x] for x in keep} if k else None   # noqa: E731
    return {"dealer": data.HOME, "without_autoflow": pick(base["kpis"]),
            "before_recovery": pick(kpi.compute(cur["schedule"], s["ros"], s["techs"], s["bays"], ready, 0, 0, det["blocked"])),
            "approved_plan": pick(now), "approved_policy": (s["approved"] or {}).get("policy"),
            "note": "Simulated results computed from today's data."}


def what_if_transfer_delay(minutes, dealer=None, part=None):
    """Replan on a copy of the state as if an approved transfer ran late. Nothing is changed."""
    s = O.STATE
    if not s["approved"]:
        raise ValueError("Approve a recovery plan first: a transfer delay is replanned against the approved plan.")
    minutes = int(minutes)
    if not 0 < minutes <= O.MAX_DELAY_MIN:
        raise ValueError(f"'minutes' must be between 1 and {O.MAX_DELAY_MIN}.")
    lines = [l for r in s["approved"]["sourcing"] for l in r.get("lines", [])]
    if not lines:
        raise ValueError("The approved plan has no transfers.")
    if dealer is None or part is None:
        dealer, part = lines[0]["dealer"], lines[0]["part"]
    if not any(l["dealer"] == dealer and l["part"] == part for l in lines):
        raise ValueError(f"The approved plan has no transfer of {part} from {dealer}.")
    c = {k: copy.deepcopy(s[k]) for k in ("ros", "techs", "bays", "inv", "delays")}
    c.update(approved=None, schedule=None, events=[], history=[])
    for l in lines:                                          # give back what the approved plan reserved
        c["inv"][(l["dealer"], l["part"])]["reserved"] -= l["qty"]
    c["delays"][(dealer, part)] = c["delays"].get((dealer, part), 0) + minutes
    before = s["approved"]["kpis"]
    prev = copy.deepcopy(s["schedule"])
    new = O.plan(s["approved"]["policy"], prev=prev, state=c)
    changed = []
    for i, n in new["schedule"].items():
        o = prev.get(i)
        if o and (o["tech"], o["start"], o["deferred"]) != (n["tech"], n["start"], n["deferred"]):
            changed.append({"ro": i, "before": _slot(o), "after": _slot(n),
                            "parts_ready_before": _clock(s["approved"]["ready"].get(i)),
                            "parts_ready_after": _clock(new["ready"].get(i))})
    pick = lambda k: {x: k[x] for x in ("scheduled", "late_orders", "weighted_lateness", "sourcing_cost")}   # noqa: E731
    after = pick(new["kpis"])
    delayed = [i for i in new["ready"] if new["ready"][i] is not None and s["approved"]["ready"].get(i) is not None
               and new["ready"][i] > s["approved"]["ready"][i]]
    caveat = None
    if not delayed:
        caveat = "The delay does not move any order's parts-ready time, so no order has to wait longer for parts."
    elif after["weighted_lateness"] < before["weighted_lateness"]:
        caveat = ("The replan is a fresh time-limited search and found a better arrangement than the approved plan, "
                  f"so lateness does not rise even though {len(delayed)} order(s) get their parts later.")
    return {"dealer": dealer, "part": part, "minutes": minutes,
            "scenario": f"{part} from {dealer} ({DEALERS[dealer]['name']}) arrives {minutes} min late",
            "orders_whose_parts_arrive_later": delayed, "caveat": caveat,
            "before": pick(before), "after_replan": after, "orders_changed": len(changed),
            "changes": changed[:12], "new_sources": [_line(l) for r in new["sourcing"] for l in r.get("lines", [])],
            "plan_verified_by_z3": new["verification"]["verified"],
            "note": "Nothing was changed. Use the Recovery Center disruption form to apply and approve it."}


TOOLS = {
    "list_blocked_orders": (list_blocked_orders, "Repair orders blocked by missing parts today, with the missing parts, urgency, promised time and the slot each has in the current plan.", {}),
    "get_order": (get_order, "Everything about one repair order: vehicle, job, parts need and cover, promised time, its slot in the plan.", {"ro_id": "Repair order id, e.g. RO-U009879"}),
    "why_source": (why_source, "Why parts for an order (or a part) come from the chosen dealers: the chosen lines, policy weights, rejected candidates with reasons, and next-best combinations.", {"ro_id": "Repair order id (optional)", "part": "Part id (optional)"}),
    "sourcing_options": (sourcing_options, "For a blocked order, the fastest, cheapest and best-trade-off sourcing options with cost, arrival and the earliest the order could start.", {"ro_id": "Repair order id"}),
    "technicians_for_order": (technicians_for_order, "Technicians qualified for an order's skill, with shifts and booked jobs, and who the plan assigned.", {"ro_id": "Repair order id"}),
    "network_stock": (network_stock, "Available stock of a part at every location, plus approved interchangeable parts.", {"part_id": "Part id, e.g. OIL-NEX-AM"}),
    "get_kpis": (get_kpis, "Operational KPIs: without AutoFlow vs before recovery vs the approved plan (on-time, lateness, parts wait, utilization, cost).", {}),
    "what_if_transfer_delay": (what_if_transfer_delay, "Simulate an approved transfer arriving late and replan on a copy; returns changed orders and the new KPIs. Changes nothing.", {"minutes": "Delay in minutes (integer)", "dealer": "Source dealer (optional, default the first transfer)", "part": "Part id (optional)"}),
}

REQUIRED = {"get_order": ["ro_id"], "sourcing_options": ["ro_id"], "technicians_for_order": ["ro_id"],
            "network_stock": ["part_id"], "what_if_transfer_delay": ["minutes"]}


def tool_specs():
    specs = []
    for name, (_, desc, params) in TOOLS.items():
        props = {k: {"type": "integer" if k == "minutes" else "string", "description": d} for k, d in params.items()}
        specs.append({"name": name, "description": desc,
                      "input_schema": {"type": "object", "properties": props, "required": REQUIRED.get(name, [])}})
    return specs


def run_tool(name, args):
    if name not in TOOLS:
        return {"error": f"unknown tool '{name}'"}
    try:
        return TOOLS[name][0](**(args or {}))
    except (ValueError, TypeError, KeyError, StopIteration) as e:
        return {"error": str(e) or f"{name} could not answer that"}


SYSTEM = """You are the recovery assistant for a dealership service operation. You answer questions about today's \
repair orders, parts shortages, sourcing decisions, technician and bay schedules, and recovery plans.

Rules:
- Only state facts that a tool returned in this conversation. Never invent inventory, compatibility, prices, \
arrival times or schedule results. If a tool returns an error or nothing, say so plainly.
- Call tools for every factual question, then answer from their results. Several tool calls are fine.
- Times are clock times (08:00 opening) or minutes after opening as named; money is in rupees (₹).
- For "what if" questions use what_if_transfer_delay; it changes nothing. Say that the user can apply it in the \
Recovery Center.
- Keep answers short and concrete: lead with the answer, then the numbers behind it. Use plain text and short lists."""


# ---- LLM loop ---------------------------------------------------------------------------------------------------

def llm_available():
    return provider() is not None


def _summ(result):
    if isinstance(result, dict) and "error" in result:
        return result["error"]
    return json.dumps(result, default=str)[:160] + ("…" if len(json.dumps(result, default=str)) > 160 else "")


def _post(url, key, body):
    import httpx
    r = httpx.post(url, json=body, headers={"Authorization": f"Bearer {key}"}, timeout=60)
    r.raise_for_status()
    return r.json()


def ask_openai_compatible(question, history=None):
    """The same tool loop over the OpenAI chat-completions format (Gemini, Groq, OpenRouter, ...)."""
    prov = provider()
    key = os.getenv("LLM_API_KEY") or os.getenv("GEMINI_API_KEY")
    base = (GEMINI_URL if prov == "gemini" else os.getenv("LLM_BASE_URL") or "").rstrip("/")
    if not base:
        raise ValueError("Set LLM_BASE_URL for an OpenAI-compatible provider.")
    model = model_name()
    tools = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                               "parameters": t["input_schema"]}} for t in tool_specs()]
    messages = [{"role": "system", "content": SYSTEM}]
    messages += [{"role": m["role"], "content": m["content"]} for m in (history or [])
                 if m.get("role") in ("user", "assistant") and m.get("content")]
    messages.append({"role": "user", "content": question})
    calls = []
    for _ in range(MAX_STEPS):
        msg = _post(f"{base}/chat/completions", key,
                    {"model": model, "messages": messages, "tools": tools, "max_tokens": 1200})["choices"][0]["message"]
        uses = msg.get("tool_calls") or []
        if not uses:
            return {"answer": (msg.get("content") or "").strip() or "I could not produce an answer.",
                    "tool_calls": calls, "mode": "llm", "model": model}
        messages.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": uses})
        for u in uses:
            try:
                args = json.loads(u["function"].get("arguments") or "{}")
            except ValueError:
                args = {}
            out = run_tool(u["function"]["name"], args)
            calls.append({"name": u["function"]["name"], "input": args, "result": out, "summary": _summ(out)})
            messages.append({"role": "tool", "tool_call_id": u["id"], "content": json.dumps(out, default=str)[:12000]})
    return {"answer": "I needed too many steps to answer that. Try a narrower question.", "tool_calls": calls,
            "mode": "llm", "model": model}


def ask_llm(question, history=None):
    if provider() in ("gemini", "openai"):
        return ask_openai_compatible(question, history)
    import anthropic
    client = anthropic.Anthropic()
    messages = [{"role": m["role"], "content": m["content"]} for m in (history or [])
                if m.get("role") in ("user", "assistant") and m.get("content")]
    messages.append({"role": "user", "content": question})
    calls = []
    for _ in range(MAX_STEPS):
        resp = client.messages.create(model=model_name(), max_tokens=1200, system=SYSTEM, tools=tool_specs(),
                                      messages=messages)
        uses = [b for b in resp.content if b.type == "tool_use"]
        if not uses:
            text = "".join(b.text for b in resp.content if b.type == "text").strip()
            return {"answer": text or "I could not produce an answer.", "tool_calls": calls, "mode": "llm", "model": model_name()}
        messages.append({"role": "assistant", "content": resp.content})
        results = []
        for u in uses:
            out = run_tool(u.name, dict(u.input))
            calls.append({"name": u.name, "input": dict(u.input), "result": out, "summary": _summ(out)})
            results.append({"type": "tool_result", "tool_use_id": u.id,
                            "content": json.dumps(out, default=str)[:12000],
                            **({"is_error": True} if isinstance(out, dict) and "error" in out else {})})
        messages.append({"role": "user", "content": results})
    return {"answer": "I needed too many steps to answer that. Try a narrower question.", "tool_calls": calls,
            "mode": "llm", "model": model_name()}


# ---- offline mode: the same tools, driven by keywords ------------------------------------------------------------

RO_ID = re.compile(r"\b((?:RO|LIVE)-[A-Z0-9]+)\b", re.I)
PART_ID = re.compile(r"\b([A-Z]{2,4}-[A-Z0-9]{2,4}(?:-[A-Z]{2})?)\b")


def _fmt_blocked(r):
    if not r["blocked"]:
        return "No repair orders are blocked by parts right now."
    lines = [f"{r['blocked_count']} of {r['orders_today']} orders are blocked by parts at {r['dealer']}:"]
    for b in r["blocked"][:12]:
        miss = ", ".join(f"{m['part']} (short {m['short_by']})" for m in b["missing_parts"])
        slot = b["slot_in_current_plan"] or {}
        when = f"planned {slot['start']}–{slot['end']}" if slot.get("scheduled") else "not scheduled yet"
        lines.append(f"- {b['ro']} · {b['job']} · urgency {b['urgency']} · promised {b['promised']} · needs {miss} · {when}")
    return "\n".join(lines)


def _fmt_why(r):
    out = [f"Basis: {r['basis']}."]
    for h in r["sourcing"]:
        if h.get("feasible") is False:
            out.append(f"- {h['part']}: {h['reason']}")
            continue
        src = "; ".join(f"{l['qty']}× {l['part']} from {l['dealer']} ({l['dealer_name']}), arrives in {l['arrives_after_min']} min, "
                        f"₹{l['unit_price_inr']:,}/unit + ₹{l['fee_inr']:,} fee, reliability {int(l['reliability'] * 100)}%"
                        for l in h["chosen"])
        w = h["weights"]
        out.append(f"- {h['part']}: {src}. Weights eta {w['eta']:.2f} / cost {w['cost']:.2f} / reliability {w['rel']:.2f}.")
        for rj in h["rejected"][:4]:
            out.append(f"    rejected {rj['dealer']} {rj['part']}: {rj['reason']}")
    return "\n".join(out)


def _fmt_options(r):
    out = [f"{r['ro']} (promised {r['promised']}):"]
    for p in r["parts"]:
        out.append(f"- {p['part']}, short by {p['short_by']}:")
        for pol, o in p["options"].items():
            if not o.get("lines"):
                out.append(f"    {pol}: {o['reason']}")
                continue
            src = ", ".join(f"{l['qty']}× from {l['dealer']}" for l in o["lines"])
            out.append(f"    {pol}: {src} · ₹{o['total_cost_inr']:,} · starts {o['this_order_can_start']}")
        if p["earliest_for_this_order"]:
            out.append(f"  Earliest start for this order: {p['earliest_for_this_order']}.")
    return "\n".join(out)


def _fmt_techs(r):
    out = [f"{r['ro']} needs skill '{r['skill_needed']}'. Assigned in the current plan: {r['assigned_in_current_plan'] or 'nobody yet'}."]
    for t in r["qualified_technicians"]:
        out.append(f"- {t['tech']} {t['name']} · shift {', '.join(f'{a}–{b}' for a, b in t['shifts'])} · "
                   f"{len(t['booked_jobs'])} jobs booked ({t['booked_min']} of {t['shift_min']} min)")
    return "\n".join(out)


def _fmt_kpis(r):
    rows = [("Scheduled", "scheduled"), ("On time", "on_time"), ("Late jobs", "late_orders"),
            ("Weighted lateness", "weighted_lateness"), ("Avg parts wait (min)", "avg_parts_wait_min"),
            ("Technician utilization %", "tech_utilization_pct"), ("Bay utilization %", "bay_utilization_pct"),
            ("Sourcing cost ₹", "sourcing_cost")]
    out = ["Simulated results for today (without AutoFlow → approved plan):"]
    for label, k in rows:
        a = (r["without_autoflow"] or {}).get(k)
        b = (r["approved_plan"] or {}).get(k)
        out.append(f"- {label}: {a}" + (f" → {b}" if b is not None else " (no plan approved yet)"))
    return "\n".join(out)


def _fmt_stock(r):
    out = [f"{r['part']} · {r['name']} · ₹{r['unit_price_inr']:,}"]
    out += [f"- {s['location']} {s['name'] or ''}: {s['available']} available (on hand {s['on_hand']}, reserved {s['reserved']}, damaged {s['damaged']})"
            for s in r["stock"]]
    if r["interchangeable_with"]:
        out.append("Interchangeable: " + ", ".join(f"{a['part']} ({'OEM approved' if a['oem_approved'] else 'not approved'})"
                                                    for a in r["interchangeable_with"]))
    return "\n".join(out)


def _fmt_whatif(r):
    b, a = r["before"], r["after_replan"]
    out = [f"{r['scenario']}.",
           f"Late jobs {b['late_orders']} → {a['late_orders']}, weighted lateness {b['weighted_lateness']} → {a['weighted_lateness']}, "
           f"scheduled {b['scheduled']} → {a['scheduled']}. {r['orders_changed']} orders would change; "
           f"the new plan is {'verified' if r['plan_verified_by_z3'] else 'NOT verified'} by Z3."]
    if r["orders_whose_parts_arrive_later"]:
        out.append("Parts arrive later for: " + ", ".join(r["orders_whose_parts_arrive_later"]) + ".")
    if r["caveat"]:
        out.append(r["caveat"])
    def slot(x):
        return (f"{x['start']}–{x['end']} {x['tech']}" + (f", {x['minutes_late']} min late" if x["minutes_late"] else "")
                if x and x.get("scheduled") else "not scheduled")
    for c in r["changes"][:6]:
        out.append(f"- {c['ro']}: {slot(c['before'])} → {slot(c['after'])}")
    out.append(r["note"])
    return "\n".join(out)


def _minutes(text):
    m = re.search(r"(\d+(?:\.\d+)?)\s*(hours?|hrs?|h|minutes?|mins?|m)\b", text, re.I)
    if not m:
        return None
    n = float(m.group(1))
    return int(n * 60) if m.group(2).lower().startswith("h") else int(n)


def ask_offline(question):
    q = question.lower()
    ro = (RO_ID.search(question) or [None, None])[1]
    part = next((p for p in PART_ID.findall(question.upper()) if p in PARTS), None)
    calls, text = [], None

    def call(name, **args):
        out = run_tool(name, {k: v for k, v in args.items() if v is not None})
        calls.append({"name": name, "input": args, "result": out, "summary": _summ(out)})
        return out

    def render(out, fmt):
        return out["error"] if "error" in out else fmt(out)

    if "what if" in q or "delay" in q and ("transfer" in q or "hour" in q or "min" in q):
        mins = _minutes(question)
        text = render(call("what_if_transfer_delay", minutes=mins or 120, part=part), _fmt_whatif)
    elif "why" in q and (ro or part):
        text = render(call("why_source", ro_id=ro, part=part), _fmt_why)
    elif any(w in q for w in ("technician", "who can", "which tech", "assigned")) and ro:
        text = render(call("technicians_for_order", ro_id=ro), _fmt_techs)
    elif ro and any(w in q for w in ("option", "minimi", "fastest", "source", "sourcing", "delay")):
        text = render(call("sourcing_options", ro_id=ro), _fmt_options)
    elif "blocked" in q or "waiting on parts" in q or "shortage" in q:
        text = render(call("list_blocked_orders"), _fmt_blocked)
    elif any(w in q for w in ("kpi", "improv", "utiliz", "on-time", "on time", "before and after", "performance")):
        text = render(call("get_kpis"), _fmt_kpis)
    elif part and any(w in q for w in ("stock", "inventory", "have", "available")):
        text = render(call("network_stock", part_id=part), _fmt_stock)
    elif ro:
        out = call("get_order", ro_id=ro)
        text = out["error"] if "error" in out else json.dumps(out, indent=2, default=str)
    else:
        text = ("I'm running without an API key, so I can only answer from fixed patterns. Try: "
                "\"Which repair orders are blocked?\", \"Why was D3 selected for RO-U009879?\", "
                "\"What happens if the transfer is delayed by 2 hours?\", \"Which technician can handle RO-U009879?\", "
                "\"Which sourcing option minimizes the delay for RO-U009879?\", \"How much does AutoFlow improve on-time?\", "
                "or \"How much OIL-NEX-AM stock is there?\"")
    return {"answer": text, "tool_calls": calls, "mode": "offline", "model": None}


def ask(question, history=None):
    question = (question or "").strip()
    if not question:
        raise ValueError("Ask a question.")
    if llm_available():
        try:
            return ask_llm(question, history)
        except Exception as e:     # network, auth, quota: fall back rather than leave the page empty
            out = ask_offline(question)
            out["note"] = f"The language model was unavailable ({type(e).__name__}); answered by the offline router."
            return out
    return ask_offline(question)
