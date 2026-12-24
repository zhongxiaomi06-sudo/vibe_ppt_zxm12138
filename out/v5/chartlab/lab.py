from pathlib import Path
import sys, math
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Pt
from pptx.dml.color import RGBColor
from lxml import etree as E
from miyu.preview import preview_native
from pypdf import PdfReader
import pypdfium2 as pdfium
from PIL import Image
base=Path(__file__).resolve().parent
f=base/(sys.argv[1]+'.pptx')
prs=Presentation(); prs.slide_width=Pt(960);prs.slide_height=Pt(540)
C='{http://schemas.openxmlformats.org/drawingml/2006/chart}'
A='{http://schemas.openxmlformats.org/drawingml/2006/main}'
tests=['default','catlow','cross','scale','invert','label','stack','individual','format','all']
for horizontal in (True,False):
 for negative in (False,True):
  for name in tests:
   slide=prs.slides.add_slide(prs.slide_layouts[6])
   data=CategoryChartData()
   data.categories=['acoustic','bright','warm']
   data.add_series('Balance',[-4,-7,-12] if negative else [4,-7,12])
   shape=slide.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED if horizontal else XL_CHART_TYPE.COLUMN_CLUSTERED,Pt(60),Pt(30),Pt(800),Pt(455),data)
   chart=shape.chart
   s=chart.series[0]
   s.format.fill.solid();s.format.fill.fore_color.rgb=RGBColor(20,85,223)
   root=chart._chartSpace
   if name=='default' and horizontal and not negative: print(E.tostring(root,pretty_print=True).decode()[:5060])
   cat=root.find('.//'+C+'catAx')
   val=root.find('.//'+C+'valAx')
   if name in ['catlow','all']:
    cat.find(C+'tickLblPos').set('val','low')
   if name in ['cross','all']:
    c=val.find(C+'crosses');c.tag=C+'crossesAt';c.set('val','0')
   if name in ['scale','all']:
    sc=val.find(C+'scaling')
    E.SubElement(sc,C+'max',val='15')
    E.SubElement(sc,C+'min',val='-15')
   if name in ['invert','all']:s.invert_if_negative=False
   if name in ['label','all']:
    chart.plots[0].has_data_labels=True
    chart.plots[0].data_labels.show_value=True
   if name=='stack':
    root.find('.//'+C+'grouping').set('val','stacked')
   if name=='individual':
    for ix in range(3):
     s.points[ix].format.fill.solid()
     s.points[ix].format.fill.fore_color.rgb=RGBColor(20,85,223)
   if name=='format':
    E.SubElement(val.find(C+'scaling'),C+'orientation',val='maxMin')
prs.save(f)
pdf=f.with_suffix('.pdf')
preview_native(f,pdf,len(prs.slides))
with pdfium.PdfDocument(pdf) as doc:
 for i,page in enumerate(doc):
  img=page.render(scale=1).to_pil().convert('RGB')
  horiz=i<len(tests)*2
  if not horiz: img=img.transpose(Image.Transpose.ROTATE_270)
  rows=[]
  for y in range(0,img.height,5):
   pix=[j for j,(r,g,b) in enumerate(img.crop((0,y,img.width,y+1)).getdata()) if b>200 and 68<g<95 and r<25]
   if len(pix)>4:
    row=(min(pix),max(pix))
    if not rows or row!=rows[-1]:rows.append(row)
  print(i+1,tests[i%len(tests)],rows[:6])
