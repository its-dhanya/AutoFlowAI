from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.oxml.ns import qn
from PIL import Image
import os

HERE = os.path.dirname(os.path.abspath(__file__))
IMG = lambda n: os.path.join(HERE, "img", n + ".png")
rgb = lambda h: RGBColor.from_string(h.lstrip("#"))

BG, WHITE, SOFT, PEACH, LINE = "FFF8F1", "FFFFFF", "FFEDD5", "FED7AA", "F1DFCB"
ORANGE, DEEP, INK, MUT = "F97316", "EA580C", "1C1917", "78716C"
RED, GRN = "DC2626", "16A34A"
FONT = "Calibri"
TOTAL = 7

prs = Presentation()
prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
BLANK = prs.slide_layouts[6]


def box(sl, x, y, w, h, color, line=None, shape=MSO_SHAPE.RECTANGLE, radius=None):
    s = sl.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    s.fill.solid(); s.fill.fore_color.rgb = rgb(color)
    if line: s.line.color.rgb = rgb(line); s.line.width = Pt(1)
    else: s.line.fill.background()
    if radius is not None and shape == MSO_SHAPE.ROUNDED_RECTANGLE: s.adjustments[0] = radius
    s._element.spPr.append(s._element.spPr.makeelement(qn("a:effectLst"), {}))  # no shadow
    return s


def text(sl, x, y, w, h, runs, size=16, color=INK, bold=False, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, spacing=1.0, font=FONT):
    tb = sl.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame; tf.word_wrap = True; tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    paras = runs if isinstance(runs, list) else [runs]
    for i, p in enumerate(paras):
        para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        para.alignment = align; para.line_spacing = spacing
        for t, o in (p if isinstance(p, list) else [(p, {})]):
            r = para.add_run(); r.text = t; f = r.font
            f.name = o.get("font", font); f.size = Pt(o.get("size", size)); f.bold = o.get("bold", bold)
            f.color.rgb = rgb(o.get("color", color)); f.italic = o.get("italic", False)
            if o.get("link"): r.hyperlink.address = o["link"]
    return tb


def pill(sl, x, y, w, label, fill=ORANGE, tc=WHITE, h=0.32, size=11):
    s = box(sl, x, y, w, h, fill, shape=MSO_SHAPE.ROUNDED_RECTANGLE, radius=0.5)
    tf = s.text_frame; tf.margin_left = tf.margin_right = Inches(0.05); tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]; p.alignment = PP_ALIGN.CENTER
    r = p.add_run(); r.text = label; r.font.size = Pt(size); r.font.bold = True; r.font.name = FONT; r.font.color.rgb = rgb(tc)


def circle_num(sl, x, y, d, n, fill=ORANGE, size=15):
    box(sl, x, y, d, d, fill, shape=MSO_SHAPE.OVAL)
    text(sl, x, y, d, d, str(n), size=size, bold=True, color=WHITE, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)


def card(sl, x, y, w, h, fill=WHITE, line=LINE):
    return box(sl, x, y, w, h, fill, line=line, shape=MSO_SHAPE.ROUNDED_RECTANGLE, radius=0.05)


def base(sl, n, num, label, headline):
    sl.background.fill.solid(); sl.background.fill.fore_color.rgb = rgb("FFFBF7")
    text(sl, 0.75, 0.55, 8, 0.3, [[(num + "  ", {"color": DEEP}), ("—  " + label.upper(), {"color": DEEP})]], size=12, bold=True)
    text(sl, 0.75, 0.95, 11.8, 0.8, headline, size=30, bold=True, color=INK, font="Georgia")
    box(sl, 0.75, 7.0, 11.83, 0.01, LINE)
    text(sl, 0.75, 7.1, 5, 0.25, "AutoFlowAI  ·  Ideation round", size=10, color=MUT)
    text(sl, 11.6, 7.1, 0.98, 0.25, f"{n} / {TOTAL}", size=10, color=MUT, align=PP_ALIGN.RIGHT)


def shot(sl, name, x, y, w):
    iw, ih = Image.open(IMG(name)).size
    h = w * ih / iw
    box(sl, x - 0.07, y - 0.07, w + 0.14, h + 0.14, WHITE, line=LINE, shape=MSO_SHAPE.ROUNDED_RECTANGLE, radius=0.025)
    sl.shapes.add_picture(IMG(name), Inches(x), Inches(y), Inches(w), Inches(h))
    return h


# ================================================================== 1. Title
s = prs.slides.add_slide(BLANK); s.background.fill.solid(); s.background.fill.fore_color.rgb = rgb("FFFBF7")
PX = 8.7
box(s, PX, 0, 13.333 - PX, 7.5, ORANGE)
# wordmark
box(s, 0.75, 0.7, 0.34, 0.34, ORANGE)
text(s, 0.75, 0.7, 0.34, 0.34, "A", size=14, bold=True, color=WHITE, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, font="Georgia")
text(s, 1.22, 0.7, 4, 0.34, "AutoFlowAI", size=15, bold=True, color=INK, anchor=MSO_ANCHOR.MIDDLE)
# headline block
text(s, 0.75, 2.0, 7.4, 0.3, "INTELLIGENT SERVICE OPERATIONS  ·  DEALERSHIP NETWORKS", size=11, bold=True, color=DEEP)
text(s, 0.75, 2.4, 7.6, 1.3, "AutoFlowAI", size=70, bold=True, color=INK, font="Georgia")
box(s, 0.78, 3.85, 1.1, 0.06, ORANGE)
text(s, 0.75, 4.2, 7.2, 1.2, "Keeping every promised delivery on time, even when a part runs out.", size=24, color=INK, font="Georgia", spacing=1.08)
text(s, 0.75, 5.35, 6.9, 0.8, "Parts sourcing and service scheduling that recover automatically from shortages and delays.", size=14, color=MUT, spacing=1.1)
# meta row
box(s, 0.75, 6.35, 7.2, 0.012, LINE)
for k, v, x, w in [("TEAM", "Ctrl + Her", 0.75, 1.6), ("MEMBERS", "Dhanya Venkatesh  ·  Bhasvati Srishti  ·  Arulmozhi John", 2.3, 4.5), ("SUBMISSION", "Ideation round", 6.95, 1.6)]:
    text(s, x, 6.5, w, 0.22, k, size=9, bold=True, color=MUT)
    text(s, x, 6.74, w, 0.5, v, size=12.5, bold=True, color=INK, spacing=1.0)
# right panel: flow diagram
nodes = [("1", "Shortage detected", "Blocked repair orders identified"), ("2", "Network searched", "Compatible parts ranked by cost and ETA"),
         ("3", "Schedule optimised", "Technicians and bays reassigned"), ("4", "Recovery approved", "One plan, one manager decision")]
cx = PX + 0.95
for i, (n, h, d) in enumerate(nodes):
    y = 1.35 + i * 1.5
    if i < 3: box(s, cx + 0.24, y + 0.55, 0.02, 0.95, "FFD2A8")
    box(s, cx, y, 0.5, 0.5, WHITE)
    text(s, cx, y, 0.5, 0.5, n, size=16, bold=True, color=DEEP, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, font="Georgia")
    text(s, cx + 0.85, y - 0.02, 3.2, 0.3, h, size=16, bold=True, color=WHITE)
    text(s, cx + 0.85, y + 0.3, 3.1, 0.5, d, size=11.5, color="FFE9D6", spacing=1.0)

# ================================================================== 2. The problem
s = prs.slides.add_slide(BLANK)
base(s, 2, "01", "The problem", "When a part is missing, the whole service day stalls")
# left: statement
box(s, 0.75, 2.2, 0.07, 3.9, ORANGE)
text(s, 1.1, 2.15, 3.9, 0.3, "THE CORE PROBLEM", size=11, bold=True, color=DEEP)
text(s, 1.1, 2.55, 3.9, 3.6, "Dealerships have no single system that links parts availability across branches with technician and bay capacity.",
     size=22, color=INK, font="Georgia", spacing=1.12)
text(s, 1.1, 5.3, 3.8, 0.9, "So recovery from a shortage is manual, slow and local.", size=15, bold=True, color=DEEP, spacing=1.1)
# right: timeline
text(s, 5.9, 2.15, 6.6, 0.3, "A TYPICAL MORNING AT A DEALERSHIP", size=11, bold=True, color=MUT)
rows = [("08:00", "Shortage discovered", "A brake job is booked, but the part shows zero available, and a second job needs it too."),
        ("08:20", "The phone calls begin", "An advisor rings other dealerships one by one. Stock may be reserved, damaged or the wrong fit."),
        ("09:00", "The schedule unravels", "The technician and bay wait or are reshuffled by hand, and other jobs slip behind."),
        ("09:30", "Customer is told “later”", "The promised completion time is missed, and the customer hears about it last.")]
for i, (t, h, d) in enumerate(rows):
    y = 2.55 + i * 1.08
    box(s, 5.9, y - 0.12, 6.68, 0.01, LINE)
    text(s, 5.9, y, 0.95, 0.35, t, size=17, bold=True, color=DEEP, font="Georgia")
    text(s, 6.95, y, 5.6, 0.3, h, size=16, bold=True)
    text(s, 6.95, y + 0.36, 5.55, 0.6, d, size=13, color=MUT, spacing=1.05)
box(s, 5.9, 2.55 + 4 * 1.08 - 0.12, 6.68, 0.01, LINE)

# ================================================================== 3. Why it happens
s = prs.slides.add_slide(BLANK)
base(s, 3, "02", "Why it’s a problem", "Three gaps make recovery slow and error-prone")
cols = [(0.75, "GAP"), (4.35, "WHAT HAPPENS TODAY"), (9.1, "CONSEQUENCE")]
for x, l in cols: text(s, x, 2.0, 3.5, 0.25, l, size=10.5, bold=True, color=MUT)
box(s, 0.75, 2.35, 11.83, 0.02, INK)
gaps = [("1", "No network visibility", "Stock lives in separate dealer silos. A surplus part at one branch is invisible to the branch that needs it.", "Delays start before any decision is made."),
        ("2", "Compatibility is uncertain", "Fitment is checked from memory or part-number lookalikes. Reserved or damaged units look “in stock”.", "Wrong or unusable parts get ordered."),
        ("3", "Parts and schedule are disconnected", "Sourcing is decided without knowing technician or bay capacity, and plans are rebuilt by hand after every delay.", "Small disruptions become cascading delays.")]
for i, (n, h, d, c) in enumerate(gaps):
    y = 2.55 + i * 1.18
    text(s, 0.75, y, 0.5, 0.5, n, size=30, bold=True, color=ORANGE, font="Georgia")
    text(s, 1.3, y + 0.05, 2.8, 0.7, h, size=17, bold=True, spacing=1.0)
    text(s, 4.35, y + 0.05, 4.4, 0.9, d, size=13, color=MUT, spacing=1.08)
    text(s, 9.1, y + 0.05, 3.4, 0.9, c, size=15, bold=True, color=DEEP, spacing=1.05)
    box(s, 0.75, y + 1.03, 11.83, 0.01, LINE)
box(s, 0.75, 6.2, 11.83, 0.55, SOFT)
box(s, 0.75, 6.2, 0.07, 0.55, ORANGE)
text(s, 1.05, 6.2, 11.3, 0.55, [[("Root cause:  ", {"bold": True, "color": DEEP}), ("decisions are made in separate steps, by different people, each with only partial information.", {})]], size=14, anchor=MSO_ANCHOR.MIDDLE)

# ================================================================== 4. The impact
s = prs.slides.add_slide(BLANK)
base(s, 4, "03", "The impact", "One shortage hits customers, workshop and revenue")
imp = [("CUSTOMER", "Missed promises", ["Promised completion time slips", "Repeated follow-up calls", "Lower trust and repeat business"]),
       ("WORKSHOP", "Wasted capacity", ["Skilled technicians and bays sit idle", "Delays cascade to other jobs", "Overtime to catch up"]),
       ("DEALERSHIP", "Lost value", ["Billable hours lost on every disruption", "Expedited transfers bought in a hurry", "Surplus stock elsewhere goes unused"])]
for i, (who, h, bl) in enumerate(imp):
    x = 0.75 + i * 4.0
    box(s, x, 2.0, 3.65, 0.06, ORANGE)
    text(s, x, 2.2, 3.6, 0.25, who, size=11, bold=True, color=DEEP)
    text(s, x, 2.5, 3.6, 0.5, h, size=22, bold=True, font="Georgia")
    for j, b in enumerate(bl):
        yy = 3.2 + j * 0.5
        text(s, x, yy, 0.25, 0.4, "•", size=16, bold=True, color=ORANGE)
        text(s, x + 0.28, yy + 0.02, 3.3, 0.45, b, size=14, color=INK, spacing=1.0)
# stat band
box(s, 0.75, 4.95, 11.83, 1.85, INK)
text(s, 1.1, 5.12, 5.2, 0.25, "ILLUSTRATED IN OUR SIMULATION", size=10.5, bold=True, color="FDBA74")
text(s, 1.1, 5.45, 3.9, 1.2, "A workshop day with 10 repair orders and 3 parts-blocked jobs, run the usual first-come-first-served way.", size=14, color="E7E5E4", spacing=1.1)
for i, (big, lab) in enumerate([("4 of 10", "repairs finish late"), ("230 min", "total lateness"), ("97 min", "average wait for parts")]):
    x = 5.75 + i * 2.35
    box(s, x - 0.25, 5.2, 0.01, 1.3, "57534E")
    text(s, x, 5.25, 2.1, 0.7, big, size=30, bold=True, color="FDBA74", font="Georgia")
    text(s, x, 6.0, 2.0, 0.5, lab, size=12.5, color="E7E5E4", spacing=1.0)
text(s, 5.9, 6.55, 6.5, 0.22, "Simulated on synthetic data, not field results.", size=9.5, color="A8A29E")

# ================================================================== 5. What we'll build
s = prs.slides.add_slide(BLANK)
base(s, 5, "04", "What we propose to build", "One engine from shortage to recovered schedule")
pipe = [("Detect", "Shortages and the repair orders they block"), ("Discover", "Compatible parts across every branch"),
        ("Rank", "Fastest, cheapest and best trade-off"), ("Schedule", "Technicians and bays, optimised"),
        ("Approve", "One clear plan for the manager"), ("Replan", "Re-optimise when reality changes")]
cw = 1.88
for i, (h, d) in enumerate(pipe):
    x = 0.75 + i * (cw + 0.11)
    box(s, x, 2.0, cw, 0.05, ORANGE)
    text(s, x, 2.15, cw, 0.25, f"0{i+1}", size=11, bold=True, color=DEEP)
    text(s, x, 2.4, cw, 0.4, h, size=18, bold=True, font="Georgia")
    text(s, x, 2.85, cw - 0.1, 0.7, d, size=12, color=MUT, spacing=1.05)
feats = [("Exact compatibility", "OEM numbers, make/model/year fitment and an approved-interchange table. No fuzzy matching, so no wrong-part orders."),
         ("Optimised, not guessed", "Google OR-Tools CP-SAT assigns technicians and bays within skill, shift, bay-type and promised-time limits."),
         ("Self-healing, human-approved", "A delay, stock-out or absence triggers a replan with a plain-English “what changed”. A manager approves every plan.")]
for i, (h, d) in enumerate(feats):
    y = 3.75 + i * 0.88
    text(s, 0.75, y - 0.04, 0.5, 0.5, str(i + 1), size=26, bold=True, color=ORANGE, font="Georgia")
    text(s, 1.3, y, 5.0, 0.3, h, size=16, bold=True)
    text(s, 1.3, y + 0.33, 4.9, 0.7, d, size=12.5, color=MUT, spacing=1.06)
text(s, 6.9, 3.6, 5.7, 0.25, "FROM THE WORKING PROTOTYPE", size=10.5, bold=True, color=DEEP)
h = shot(s, "gantt", 6.97, 3.95, 5.55)
box(s, 0.75, 6.4, 11.83, 0.5, SOFT)
box(s, 0.75, 6.4, 0.07, 0.5, ORANGE)
text(s, 1.05, 6.4, 11.4, 0.5, [[("Why we’re different:  ", {"bold": True, "color": DEEP}), ("sourcing and scheduling solved as one problem, with automatic, manager-approved replanning.", {})]], size=13.5, anchor=MSO_ANCHOR.MIDDLE, spacing=1.0)

# ================================================================== 6. Tech stack
s = prs.slides.add_slide(BLANK)
base(s, 6, "05", "Tech stack", "The stack we will build on")
for x, l in [(0.75, "LAYER"), (3.0, "TECHNOLOGY"), (6.9, "WHAT IT DOES"), (11.35, "STATUS")]:
    text(s, x, 2.0, 3.5, 0.25, l, size=10.5, bold=True, color=MUT)
box(s, 0.75, 2.35, 11.83, 0.02, INK)
stack = [("Interface", "React, TypeScript", "Control tower, schedule Gantt, sourcing options and one-click approval. Demo UI is plain JavaScript, rebuilt in React.", False),
         ("Backend", "Python, FastAPI", "Sourcing, shortage detection, recovery and disruption services behind a clean REST API.", True),
         ("Optimisation", "Google OR-Tools CP-SAT + Microsoft Z3", "CP-SAT assigns technicians and bays (in the demo). Z3 formally verifies compatibility and scheduling rules (planned).", True),
         ("Data", "In-memory now, PostgreSQL next", "Synthetic dealers, parts, fitment and repair orders today. Scales to 200 parts and 100–200 repair orders.", False),
         ("AI assistant", "LLM with tool calling", "Answers “why this plan?” by calling the engine, so every answer is grounded in real data.", False)]
for i, (lay, tech, what, built) in enumerate(stack):
    y = 2.55 + i * 0.78
    text(s, 0.75, y + 0.04, 2.1, 0.4, lay, size=17, bold=True, font="Georgia")
    text(s, 3.0, y + 0.06, 3.7, 0.6, tech, size=15, bold=True, color=DEEP, spacing=1.0)
    text(s, 6.9, y + 0.06, 4.2, 0.65, what, size=12, color=MUT, spacing=1.05)
    if built: pill(s, 11.35, y + 0.06, 1.2, "Demo + planned" if lay=="Optimisation" else "In the demo", fill=ORANGE, tc=WHITE, size=10.5)
    else: pill(s, 11.35, y + 0.06, 1.2, "Planned", fill=SOFT, tc=DEEP, size=10.5)
    box(s, 0.75, y + 0.68, 11.83, 0.01, LINE)
box(s, 0.75, 6.55, 11.83, 0.35, SOFT)
box(s, 0.75, 6.55, 0.07, 0.35, ORANGE)
text(s, 1.05, 6.55, 11.4, 0.35, [[("Design principle:  ", {"bold": True, "color": DEEP}), ("AI explains and recommends, the optimiser decides, and a manager approves.", {})]], size=12.5, anchor=MSO_ANCHOR.MIDDLE, spacing=1.0)

# ================================================================== 7. Demo + next steps
s = prs.slides.add_slide(BLANK)
base(s, 7, "06", "Live demo and next steps", "See it working, and where it goes next")
box(s, 0.75, 2.0, 5.6, 2.3, ORANGE)
text(s, 1.1, 2.2, 4.9, 0.3, "WATCH THE DEMO", size=11, bold=True, color="FFE9D6")
text(s, 1.1, 2.55, 4.9, 0.9, "Shortage, sourcing, schedule, disruption and replan in about three minutes.", size=19, color=WHITE, font="Georgia", spacing=1.1)
DEMO = "https://drive.google.com/file/d/1iPRQeLTmfHCi_owS8tLx40F1IXNSPGqW/view?usp=sharing"
box(s, 1.1, 3.45, 4.9, 0.5, WHITE)
text(s, 1.1, 3.45, 4.9, 0.5, [[("Watch the 3-minute demo  ↗", {"link": DEMO})]], size=14, bold=True, color=DEEP, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
text(s, 1.1, 4.02, 4.9, 0.25, "drive.google.com/file/d/1iPRQeLTmfHCi_owS8tLx40F1IXNSPGqW", size=9, color="FFF1E3")
text(s, 6.9, 2.0, 5.7, 0.25, "SIMULATED RESULTS", size=10.5, bold=True, color=DEEP)
text(s, 9.55, 2.0, 1.3, 0.25, "BASELINE", size=10, bold=True, color=MUT, align=PP_ALIGN.RIGHT)
text(s, 11.0, 2.0, 1.58, 0.25, "AUTOFLOWAI", size=10, bold=True, color=DEEP, align=PP_ALIGN.RIGHT)
box(s, 6.9, 2.32, 5.68, 0.02, INK)
res = [("Repairs on time", "6 / 10", "10 / 10"), ("Weighted lateness", "690", "0"), ("Avg. repair turnaround", "221 min", "182 min"), ("Sourcing cost", "₹15,500", "₹16,300")]
for i, (a_, b_, c_) in enumerate(res):
    y = 2.5 + i * 0.45
    text(s, 6.9, y, 3.0, 0.3, a_, size=14, color=INK)
    text(s, 9.55, y, 1.3, 0.3, b_, size=14, color=MUT, align=PP_ALIGN.RIGHT)
    text(s, 11.0, y, 1.58, 0.3, c_, size=14, bold=True, color=DEEP, align=PP_ALIGN.RIGHT)
    box(s, 6.9, y + 0.37, 5.68, 0.01, LINE)
text(s, 0.75, 4.75, 8, 0.25, "WHAT’S NEXT", size=11, bold=True, color=MUT)
ph = [("BUILD", "Foundation", "PostgreSQL, 200 parts, 100–200 repair orders, shortage detection at scale"),
      ("OPTIMISE", "Optimisation depth", "Multi-order CP-SAT, competing resources, unified recovery workflow and approval"),
      ("PROVE", "Resilience and proof", "Live disruptions, tool-grounded AI assistant, control tower and before/after analytics")]
for i, (d, h_, t) in enumerate(ph):
    x = 0.75 + i * 4.0
    box(s, x, 5.1, 3.65, 0.05, ORANGE)
    text(s, x, 5.25, 3.6, 0.25, d, size=10.5, bold=True, color=DEEP)
    text(s, x, 5.5, 3.6, 0.4, h_, size=18, bold=True, font="Georgia")
    text(s, x, 5.95, 3.55, 0.8, t, size=12.5, color=MUT, spacing=1.06)
text(s, 0.75, 6.72, 11.8, 0.25, "Simulated on synthetic data: 10 repair orders, 5 dealers, 6 technicians, 5 bays. Baseline = dealers called in directory order, jobs scheduled first-come-first-served.", size=9, color=MUT)

out = os.path.join(HERE, "AutoFlowAI_Pitch.pptx")
prs.save(out); print(out)
