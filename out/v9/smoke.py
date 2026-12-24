import json,sys,shutil
from pathlib import Path
from subprocess import check_output
folder=Path.cwd()
src=folder/"examples/three-directions.json"
cmd=folder/"out/v9/isolated/bin/miyu"
out=folder/"out/v9"/sys.argv[1]
out.mkdir()
def run_cli(*args):
    return check_output([cmd,"directions",*args],cwd=out).decode()
print(run_cli("plan",src,"--size","1000","1250","--require","概念稿","-o","job")[:80])
for i,slot in enumerate(json.load((out/"job/plans.json").open()),1):
    x,y,w,h=slot["boxes"]["art"]
    c=slot["ink"]
    draw=[f'<circle cx="{w/2}" cy="{h/2}" r="{min(w,h)*.25}"/>',f'<path d="M 2 {h-1} L {w*.4} 10 L {w-1} {h*.8} Z"/>',f'<rect width="{w*.55}" height="{h*.95}"/>'][i-1]
    svg=out/f"{i}.svg"
    svg.write_text(f'<svg viewBox="0 0 {w} {h}" fill="{c}">{draw}</svg>')
    print(run_cli("draw","job",str(i),svg))
print(run_cli("finish","job"))
print(run_cli("proof","job","-o","proof")[-120:])
assert json.loads((out/"proof/directions.json").read_bytes())["technical_pass"]
