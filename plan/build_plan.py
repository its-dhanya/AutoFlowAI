from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, KeepTogether
import os

OR, DEEP, INK, MUT, SOFT, LINE = map(colors.HexColor, ["#F97316", "#C2410C", "#1C1917", "#78716C", "#FFEDD5", "#F1DFCB"])
H = lambda n, **k: ParagraphStyle(n, **{"fontName": "Helvetica", "textColor": INK, **k})
T = H("t", fontName="Helvetica-Bold", fontSize=24, leading=28)
SUB = H("s", fontSize=11, leading=15, textColor=MUT)
H1 = H("h1", fontName="Helvetica-Bold", fontSize=15, leading=19, spaceBefore=10, spaceAfter=6, textColor=DEEP)
H2 = H("h2", fontName="Helvetica-Bold", fontSize=12, leading=15, spaceBefore=8, spaceAfter=4)
B = H("b", fontSize=9.5, leading=13)
BB = H("bb", fontName="Helvetica-Bold", fontSize=9.5, leading=13)
SM = H("sm", fontSize=8.5, leading=11.5, textColor=MUT)
WH = H("wh", fontName="Helvetica-Bold", fontSize=9, leading=12, textColor=colors.white)
P = lambda t, s=B: Paragraph(t, s)


def table(rows, widths, head=True, zebra=True):
    data = [[P(c, WH if head and i == 0 else B) if isinstance(c, str) else c for c in r] for i, r in enumerate(rows)]
    t = Table(data, colWidths=widths, repeatRows=1 if head else 0)
    st = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE),
          ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
          ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5)]
    if head: st.append(("BACKGROUND", (0, 0), (-1, 0), DEEP))
    t.setStyle(TableStyle(st)); return t


def callout(html, bg=SOFT):
    t = Table([[P(html)]], colWidths=[180 * mm])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), bg), ("LINEBEFORE", (0, 0), (0, -1), 3, OR),
                           ("LEFTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    return t


def footer(c, d):
    c.saveState(); c.setFont("Helvetica", 8); c.setFillColor(MUT)
    c.drawString(15 * mm, 10 * mm, "AutoFlowAI  ·  Team Ctrl + Her  ·  Prototype build plan")
    c.drawRightString(195 * mm, 10 * mm, f"Page {d.page}"); c.restoreState()


s = []
s += [P("AutoFlowAI: Prototype Build Plan", T), Spacer(1, 4),
      P("Team Ctrl + Her  ·  Dhanya Venkatesh, Bhasvati Srishti, Arulmozhi John  ·  29 Nov – 8 Dec 2026", SUB), Spacer(1, 10)]
s.append(callout("<b>Final deadline: Mon 8 Dec.</b>  Our internal target is earlier, so there is buffer:<br/>"
                 "<b>Sat 6 Dec, 11:59 PM</b>: feature freeze (no new features after this).<br/>"
                 "<b>Sun 7 Dec, 9:00 PM</b>: everything submission-ready (app, deck, video, README).<br/>"
                 "<b>Mon 8 Dec, 12:00 noon</b>: submit. Never at the last minute."))
s.append(Spacer(1, 8))

s.append(P("1. What we are building", H1))
s.append(P("Extend the working demo into a full prototype on the stack we pitched: React + TypeScript frontend, FastAPI + PostgreSQL backend, "
           "Google OR-Tools CP-SAT for scheduling, Microsoft Z3 for rule verification, and a tool-calling LLM assistant. "
           "Scale: 5 dealers, 200 parts, 100–200 repair orders, about 15 technicians. Core flow that must always work: "
           "<b>shortage → sourcing → schedule → approval → disruption → replan</b>."))

s.append(P("2. Who owns what", H1))
s.append(table([["", "Dhanya<br/>Optimisation + AI", "Bhasvati<br/>Backend + data", "Arulmozhi<br/>Frontend"],
                [P("Owns", BB), "CP-SAT scheduler, Z3 checks, sourcing ranking, LLM assistant", "FastAPI services, PostgreSQL, data generator, disruptions, tests", "React + TypeScript app: control tower, Gantt, recovery flow, analytics"],
                [P("Starts from", BB), "scheduler.py, sourcing.py", "orchestrator.py, main.py, data.py", "frontend/ (port screens to React)"],
                [P("Done means", BB), "Solves 150 orders in under 5 s; Z3 proves every plan valid", "Postgres-backed API with 200 parts and 150 orders; all endpoints tested", "Every flow clickable end to end on real data, nothing hardcoded"]],
               [24 * mm, 52 * mm, 52 * mm, 52 * mm]))
s.append(Spacer(1, 4))
s.append(P("Roles are a default; swap them if someone is stronger elsewhere. Each person also reviews one other person's pull requests.", SM))

s.append(P("3. Shared milestones (all three)", H1))
s.append(table([["Deadline", "Milestone", "Done when"],
                ["Sat 29 Nov, 11:59 PM", "Kick-off", "GitHub repo with protected main branch; API contract written and agreed; Postgres running via Docker Compose"],
                ["Wed 3 Dec, 6:00 PM", "First integration", "React app talks to the real API, on real database, with the real solver. No mock data left"],
                ["Fri 5 Dec, 11:59 PM", "All features in", "Assistant, disruptions, approvals and analytics merged into main"],
                ["Sat 6 Dec, 11:59 PM", "Feature freeze", "Full flow run end to end 3 times without errors; demo scenarios fixed with a seed"],
                ["Sun 7 Dec, 9:00 PM", "Submission-ready", "Bugs fixed, deck updated, demo video recorded, README one-command setup works from a fresh clone"],
                ["Mon 8 Dec, 12:00 noon", "Submit", "Submitted and confirmation received"]],
               [36 * mm, 32 * mm, 112 * mm]))

def person(name, role, rows):
    out = [P(f"{name}: {role}", H2)]
    out.append(table([["Complete by", "Task", "Done when"]] + rows, [30 * mm, 70 * mm, 80 * mm]))
    return out

s.append(PageBreak())
s.append(P("4. Tasks for each person", H1))
s += person("Dhanya Venkatesh", "Optimisation + AI", [
    ["Sat 29 Nov", "Co-write the API contract (plan, schedule, diff formats)", "Contract document agreed by all three"],
    ["Mon 1 Dec", "Scale CP-SAT to many orders with competing technicians and bays; add solver time limit", "150 orders solved in under 5 s"],
    ["Tue 2 Dec", "Warm start from the approved plan, so replans change as little as possible", "Replan moves only affected jobs"],
    ["Wed 3 Dec", "Microsoft Z3 checks: fitment, skill, shift, bay type, no double booking", "Every plan passes Z3; a deliberately broken plan is caught"],
    ["Thu 4 Dec", "Sourcing ranking at scale (fastest / cheapest / balanced) across 5 dealers", "Ranked options returned for every shortage"],
    ["Fri 5 Dec", "LLM assistant with tool calls into the engine; plain-English “what changed”", "Answers “why this plan?” using only engine data, no made-up numbers"],
    ["Sun 7 Dec", "Final results table for the deck; record the demo video with the team", "Numbers in deck match the app"]])
s += person("Bhasvati Srishti", "Backend + data", [
    ["Sat 29 Nov", "Set up GitHub repo, Docker Compose with Postgres; co-write the API contract", "Anyone can run the stack with one command"],
    ["Mon 1 Dec", "Postgres schema and migrations: dealers, parts, fitment, interchange, inventory, technicians, bays, orders", "Schema created from migrations on a clean database"],
    ["Tue 2 Dec", "Data generator: 5 dealers, 200 parts, 150 repair orders, about 15 technicians", "Seeded database reproducible from one seed"],
    ["Wed 3 Dec", "Move in-memory state to Postgres; all endpoints read/write the database", "Restarting the server keeps all data"],
    ["Thu 4 Dec", "Live disruption injection (delay, stock-out, technician absent); approval workflow with audit history", "Every approval and replan is recorded"],
    ["Fri 5 Dec", "KPI endpoint (baseline vs AutoFlowAI); load test at 200 orders; pytest for every endpoint", "Tests pass in CI; load test under 10 s end to end"],
    ["Sun 7 Dec", "README with one-command setup; fresh-clone test", "A new machine runs the app from the README alone"]])
s += person("Arulmozhi John", "Frontend", [
    ["Sat 29 Nov", "Set up React + Vite + TypeScript; co-write the API contract; create mock JSON from it", "App shell runs with sidebar and routing"],
    ["Mon 1 Dec", "Control tower and repair-order list (search, filters, status)", "Screens work on mock data"],
    ["Tue 2 Dec", "Schedule Gantt component (technicians and bays, late jobs highlighted)", "Gantt renders 150 orders smoothly"],
    ["Wed 3 Dec", "Switch from mock data to the real API", "No mock data left in the app"],
    ["Thu 4 Dec", "Recovery options screen, one-click approval, disruption panel with before/after diff", "Whole core flow clickable end to end"],
    ["Fri 5 Dec", "Analytics dashboard (baseline vs AutoFlowAI); assistant chat panel", "Both screens on real data"],
    ["Sun 7 Dec", "UI polish pass; update deck screenshots", "Consistent styling, no layout breaks"]])

s.append(P("5. How we work", H1))
for t in ["<b>API contract is the boundary.</b> Changing it needs all three to agree.",
          "<b>Merge to main every day</b> through small pull requests, each reviewed by one teammate.",
          "<b>15-minute call every evening:</b> done today, doing tomorrow, blocked on.",
          "<b>Keep the old demo running</b> until the React app matches it, so we always have something to show.",
          "<b>Slipping? Cut scope, not sleep.</b> Drop in this order: assistant “what if” questions → analytics dashboard → Z3 checks "
          "(our existing validator still checks correctness). Never cut the core flow."]:
    s.append(P("•  " + t)); s.append(Spacer(1, 3))
s.append(Spacer(1, 6))
s.append(callout("<b>Biggest risk:</b> first integration on Wed 3 Dec. If the frontend and backend do not connect by Wed 9 PM, "
                 "all three stop feature work on Thu morning and fix it together before anything else."))

out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "AutoFlowAI_Team_Plan.pdf")
SimpleDocTemplate(out, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm, bottomMargin=18 * mm,
                  title="AutoFlowAI Prototype Build Plan", author="Team Ctrl + Her").build(s, onFirstPage=footer, onLaterPages=footer)
print(out)
