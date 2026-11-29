import json
from backend.app import orchestrator as O
r=O.recovery()
print(json.dumps([(g["part"],g["short_qty"],g["severity"]) for g in r["shortages"]["groups"]]))
for p,pl in r["plans"].items():
    print(p, pl["kpis"], pl["violations"], pl["solver"]["status"])
    for e in pl["explanations"]: print("  ",e)
print("base", r["baseline"]["kpis"], r["baseline"]["violations"])
O.approve("balanced")
d=O.disrupt("transfer_delay",{"minutes":240})
print(d["description"], d["previous_sourcing"], d["new_sourcing"], d["changes"], d["violations"])
