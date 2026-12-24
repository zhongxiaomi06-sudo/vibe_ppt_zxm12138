"""Read only the archived public-brief study. No model or generator is run."""
from pathlib import Path
from xml.etree import ElementTree as ET
from hashlib import sha256
from PIL import Image
import csv,json,re
from itertools import combinations
archive=Path(__file__).resolve().parents[3]
host=Path(__file__).resolve().parent
def digest(p):return sha256(p.read_bytes()).hexdigest()
def rows(p):
    with (archive/p).open(encoding="utf-8-sig") as f: return list(csv.DictReader(f))
trials={r['arm']:r for r in rows('trials.csv') if r['task']=='publications'}
assert len(trials)==4 and len({r['prompt_hash'] for r in trials.values()})==1
pics={r['code']:r for r in rows('review-book/images.csv') if r['task']=='publications' and r['age']=='new'}
artifacts={}
for arm in ['B','D']:
    job=archive/trials[arm]['input_dir']
    plans=json.loads((job/'plans.json').read_bytes())
    assert len(plans)==3
    for no,plan in enumerate(plans,1):
        code=arm+str(no)
        assert plan['title']=='Digital Inequality in Southeast Asia'
        source=job/f'art-{no}.svg'
        svg=ET.parse(source)
        title=' '.join(''.join(n.itertext()) for n in svg.iter() if n.tag.split('}')[-1]=='text')
        assert ' '.join(title.lower().split()).count(plan['title'].lower())==2
        assert digest(job/f'direction-{no}.html')==digest(archive/f'checked/publications/{arm}/{no}/source.html')
        assert digest(archive/f'checked/publications/{arm}/{no}/index.png')==pics[code]['sha256']
        artifacts[code]={'repetitions':3,'source':str(source.relative_to(archive)),'sha256':digest(source)}
records=[]
for code,w,h in [('D3',470,744),('B2',390,560),('C',602,842)]:
    if code!='C':
        svg=ET.parse(archive/artifacts[code]['source'])
        p=json.loads((archive/artifacts[code]['source']).with_name('plans.json').read_text())[int(code[1])-1]
        x,y,aw,ah=p['boxes']['art']
        assert svg.getroot().get('viewBox').replace(',',' ').split()==['0','0',str(aw),str(ah)]
        covers=[]
        for group in svg.getroot():
            if not group.get('transform','').startswith('translate'):continue
            if not any(node.get('width')==str(w) and node.get('height')==str(h) and float(node.get('x','0'))==0 and float(node.get('y','0'))==0 for node in group):continue
            tx,ty=map(int,re.findall(r'[-0-9]+',group.get('transform')))
            covers.append([tx+x,ty+y,w,h])
        assert len(covers)==2,covers
        annotation=p['boxes']['title']
        assert annotation and p['title']=='Digital Inequality in Southeast Asia'
    else:
        cfile=archive/'checked/publications/C/source.html'
        c=cfile.read_text()
        assert digest(archive/'checked/publications/C/index.png')==pics[code]['sha256']
        assert '.book,.finish{top:108px;left:var(--x);width:602px;height:842px;' in c
        assert c.count('data-role="title"')==2
        assert c.count('aria-label="Digital Inequality in Southeast Asia"')==2
        assert 'data-group="regional"]{--x:158px' in c and 'data-group="community"]{--x:840px' in c
        artifacts[code]={'repetitions':2,'source':str(cfile.relative_to(archive)),'sha256':digest(cfile)}
        covers=[[158,108,w,h],[840,108,w,h]]
        annotation=None
    image=archive/'review-book/png'/pics[code]['png']
    with Image.open(image) as im:assert im.size==(1600,1100)
    assert digest(image)==pics[code]['sha256']
    assert all(0<=left<=1600-width and 0<=top<=1100-height for left,top,width,height in covers)
    assert covers[0][0]+w<=covers[1][0]
    local=host/'figure'/image.name
    if not local.exists():local.write_bytes(image.read_bytes())
    assert digest(local)==digest(image)
    records.append({'code':code,'png':image.name,'sha256':digest(image),'width':w,'height':h,'coverage':round(100*w*h*2/(1600*1100),1),'covers':covers,'outside':annotation})
(host/'evidence.json').write_text(json.dumps(dict(pages=records,records=artifacts),indent=2))
print([(n['code'],n['coverage'],n['covers']) for n in records])
