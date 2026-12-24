"""Internal renderer edge fixtures only. No model."""
from pathlib import Path
from examples.studio.run import run,CASES
from miyu import studio,export_pptx,preview
from miyu.composition import explain
from miyu.critique import critique
from scripts.audit import audit
from miyu.models import Selection
import traceback
def choose(name,brief,title,section,page):
    return Selection(page=page,sentences=section.sentences,lead=0,support=1,intent="explain",snippet="const next = Math.min(value + 9, 100)" if section.asset and section.asset.label.endswith("jsx") else "")
studio._local_model=lambda m:m
studio._select=choose
folder=Path("out/v2lab/unit-fixture")
folder.mkdir(exist_ok=True)
for case in CASES:
    try:
        deck=run(case,"fixture")
        print(case,[s['candidates'][0]['name'] for s in explain(deck)],flush=True)
        ppt=export_pptx(deck,folder/(case+".pptx"))
        pdf=preview(ppt)
        for r in (critique(pdf,ppt),audit(ppt,pdf)):
            print(r["errors"],r["warnings"],flush=True)
    except Exception:
        traceback.print_exc()
