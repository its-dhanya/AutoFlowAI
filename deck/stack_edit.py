import copy
from pptx import Presentation
from pptx.util import Inches
SRC="/Users/dhanyavenkatesh/Downloads/Ctrl+Her_1.pptx"; OUT="/Users/dhanyavenkatesh/TekionQbit/deck/Ctrl+Her_1.pptx"
p=Presentation(SRC)
def settext(sh,t):
    para=sh.text_frame.paragraphs[0]; rs=para.runs; rs[0].text=t
    for r in rs[1:]: r._r.getparent().remove(r._r)
# slide 5: solvers wording
s5=p.slides[4]
for sh in s5.shapes:
    if sh.has_text_frame and sh.text_frame.text.startswith("Google OR-Tools CP-SAT assigns"):
        settext(sh,"Constraint solvers (Google OR-Tools, Microsoft Z3) assign technicians and bays within skill, shift and time limits.")
# slide 6: roadmap -> tech stack
s6=p.slides[5]; by={sh.shape_id:sh for sh in s6.shapes}
settext(by[33],"TECH STACK WE WILL BUILD ON")
cols=[(34,"INTERFACE","React + TypeScript","Control tower, Gantt and approval flow, rebuilt from the demo UI"),
      (38,"BACKEND AND DATA","FastAPI, Postgres","Python services for sourcing, shortage and recovery, scaled to 200 parts"),
      (42,"OPTIMISATION","OR-Tools + Z3","Google OR-Tools CP-SAT schedules; Microsoft Z3 formally verifies the rules"),
      ]
tree=s6.shapes._spTree
# clone 4th column from the third
new=[]
for sid in (42,43,44,45):
    el=copy.deepcopy(by[sid]._element); tree.append(el); new.append(el)
W,GAP=2.7,(11.83-4*2.7)/3
def place(shapes,i):
    x=0.75+i*(W+GAP)
    for sh in shapes: sh.left=Inches(x); sh.width=Inches(W if sh.height>Inches(0.1) or True else W)
for i,(sid,lab,head,desc) in enumerate(cols):
    shs=[by[sid+k] for k in range(4)]
    place(shs,i); settext(shs[1],lab); settext(shs[2],head); settext(shs[3],desc)
    shs[3].width=Inches(W-0.1)
last=[sh for sh in s6.shapes][-4:]
place(last,3); settext(last[1],"AI ASSISTANT"); settext(last[2],"LLM + tool calling"); settext(last[3],"Explains every plan by calling the engine, so answers stay grounded")
last[3].width=Inches(W-0.1)
p.save(OUT); print(len(p.slides._sldIdLst))
