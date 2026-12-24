from pathlib import Path
from pptx import Presentation
from pptx.util import Pt
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from miyu.narrative_io import Rebuild
from miyu.preview import preview_native
from miyu.chart_guard import verify_bar_directions
base=Path(__file__).parent
doc=Presentation()
doc.slide_width=Pt(960);doc.slide_height=Pt(540)
cases=[
[[4,-7,12],[-8,1,9]],
[[0,-7,12]],
[[-4,-4,-4]],
[[-4,-4,-4],[4,4,4]],
[[-4,0,-8],[12,0,-4]],
[[4,-3.125,-6.25]],
[[-4,7,-11]],
[[-7]],
]
for chart_type in (XL_CHART_TYPE.BAR_CLUSTERED,XL_CHART_TYPE.COLUMN_CLUSTERED):
 for values in cases:
  page=doc.slides.add_slide(doc.slide_layouts[6])
  data=CategoryChartData()
  data.categories=['East','North','West'][:len(values[0])]
  for i,series in enumerate(values):
   data.add_series(f'Workload {i}',series)
  sh=page.shapes.add_chart(chart_type,Pt(30),Pt(70),Pt(630),Pt(374),data)
  sh.chart.has_legend=len(values)>1
f=base/'m.pptx'
doc.save(f)
for name in ['m','a']:
 doc=Rebuild(base/f'{name}.pptx')
 p=base/f'{name}c.pptx'
 report=doc.publish(p,{i:(a,None) for i,a in enumerate(doc.slides,1)})
 preview_native(p,p.with_suffix('.pdf'),len(doc.slides))
 result=verify_bar_directions(p,p.with_suffix('.pdf'))
 print(name,[t['page'] for t in result['charts'] if t['status']=='verified'])
 for t in result['charts']:
  if t['status']!='verified':print(t)
