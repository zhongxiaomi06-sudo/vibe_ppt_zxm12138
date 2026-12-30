"use strict";
// Chromium is a font oracle. No user HTML, scripts or URLs enter this process.
const path=require('node:path'), fs=require('node:fs');
const root=path.resolve(__dirname,'../../..');
const {chromium}=require(require.resolve('playwright',{paths:[
    process.cwd(),path.join(root,'experiments/latin-ui'),path.join(root,'out/v7/vendor')
]}));
const payload=JSON.parse(fs.readFileSync(0,'utf8'));
async function fit({size:[W,H],concepts,revision=1,fonts}){
  const modern=revision>=2, typed=revision>=3, intent=revision===4;
  if(typed){
    const sheet=document.createElement("style");
    sheet.textContent=fonts;
    document.head.appendChild(sheet);
    await Promise.all([...document.fonts].map(face=>face.load()));
    await document.fonts.ready;
    const loaded=new Set([...document.fonts].filter(f=>f.status==="loaded").map(f=>f.family));
    for(const c of concepts){
      c.cast.loaded=Object.keys(c.cast.files).every(k=>loaded.has('my-'+k));
      if(!c.cast.loaded)throw Error("missing measured face");
    }
  }
  const segmenter=modern?new Intl.Segmenter('zh',{granularity:'word'}):null;
  const S=Math.min(W,H), U=Math.sqrt(W*H);
  const node=document.createElement("div");
  document.body.appendChild(node);
  const cache=new Map();
  function measure(style,width,px,text,heading) {
    const key=JSON.stringify([style,width,px,text,heading]);
    if(cache.has(key))return cache.get(key);
    node.style.cssText=style+';position:absolute;top:0;left:0;width:'+width+'px;font-size:'+px+'px;height:auto;';
    if(heading)node.innerHTML=heading; // escaped text and a single trusted span
    else node.textContent=text;
    const range=document.createRange();
    range.selectNodeContents(node);
    const rs=[...range.getClientRects()].filter(r=>r.width>0.2);
    // Some CJK faces descend below their line box. Budget the actual scrolling
    // extent before packing neighbours, not just the nominal baseline grid.
    const h=Math.max(Math.ceil(node.getBoundingClientRect().height),typed?node.scrollHeight+1:0);
    const line=parseFloat(getComputedStyle(node).lineHeight);
    const rowBounds=new Map();
    for(const r of rs){
      const id=typed?Math.floor((r.top+r.height*.5)/line):Math.round(r.top);
      const prev=rowBounds.get(id)||[Infinity,-Infinity];
      rowBounds.set(id,[Math.min(prev[0],r.left),Math.max(prev[1],r.right)]);
    }
    const rows=rowBounds.size, widths=[...rowBounds.values()].map(([x,y])=>y-x);
    // Historical plans used the largest Range fragment, even for multi-run titles.
    const extent=typed?Math.max(...widths,0):Math.max(...rs.map(r=>r.width),0);
    const measure={h,rows,extent,rag:Math.min(...widths)/Math.max(1,...widths),fits:node.scrollWidth<=width&&rs.length>0&&
        rs.every(r=>r.left>=-1&&r.right<=width+1)};
    cache.set(key,measure);return measure;
  }
  function options(c){
    const all=['eyebrow','title','lead','note'].filter(k=>c[k]);
    const out=[];
    const display=c.focus==='type', large=c.focus==='art', dual=c.focus==='pair';
    // Reserve an optical inset even on asymmetrical and full-bleed canvases.
    const pad=Math.round(S*(large||dual?.051:.063));
    const gutter=Math.ceil(S*(display?.052:.046));
    const aspect=c.aspect;
    const desired=(large?.61:dual?.65:display?.415:.51);
    function pack(keys,x,y,w,h,align,anchor){
      if(!keys.length)return {boxes:{},font:{},css:{},lines:{},value:0};
      const title=keys.includes('title');
      const gap=Math.max(4,Math.round(Math.min(U*.023,h*.065)));
      const hasCJK=/[\u2e80-\u9fff]/u.test(c.title);
      const mult={title:(hasCJK?1.18:1.04),lead:1,eyebrow:1,note:1};
      const factor=modern && (large||dual) ? .76 : 1;
      const biggest={title:Math.min(S*.29,U*(display?.184:.146))*factor,lead:U*.038*factor,note:U*.021,eyebrow:U*.02};
      const smallest={title:Math.max(18,U*.042),lead:Math.max(13,U*.021),note:Math.max(11,U*.014),eyebrow:Math.max(11,U*.014)};
      function attempt(t){
        const sizes={},measurements={},css={};
        let total=gap*(keys.length-1);
        for(const k of keys){
          const r=k==='title'?t:Math.min(1,.35+.82*t);
          const size=Math.floor(smallest[k]+(biggest[k]-smallest[k])*r*mult[k]);
          const style=c.styles[k]+';text-align:'+align+';';
          const m=measure(style,w,size,c[k],typed&&k==='title'?c.headline:null);
          if(!m.fits || m.rows>({title:5,lead:5,eyebrow:2,note:3})[k])return;
          total+=m.h;
          sizes[k]=size;measurements[k]=m;css[k]=style;
        }
        if(total>h)return;
        return {font:sizes,total,measurements,css};
      }
      let low=0,high=1,p=attempt(0);
      for(let i=0;i<7;i++){
        let t=(low+high)/2, a=attempt(t);
        if(a){low=t;p=a;}else high=t;
      }
      if(!p)return;
      const boxes={}, lines={};
      let top=y+Math.round((h-p.total)*anchor);
      for(const k of keys){
        boxes[k]=[x,top,w,p.measurements[k].h];top+=p.measurements[k].h+gap;
        lines[k]=p.measurements[k].rows;
      }
      const value=(title? 1.18*Math.log(p.font.title/U*20)+.42*p.measurements.title.extent/w-.16*Math.max(0,lines.title-3):0)
        -.85*Math.max(0,.48-p.total/h)
        -(typed&&title?Math.max(0,.42-p.measurements.title.rag)*1.6:0);
      return {boxes,font:p.font,css:p.css,lines,value};
    }
    // Slice the canvas along either axis, then allow the caption to move to the far edge.
    for(const side of ['north','west','south','east']){
      const horizontal=side==='west'||side==='east';
      const first=side==='west'||side==='north';
      const bleed=c.bleed;
      const inset=bleed?0:pad;
      const span=(horizontal?W:H)-pad-inset-gutter;
      for(const share of [.35,.41,.46,.51,.56,.60,.64,.68,.72,.76,.80]){
        const extent=Math.floor(span*share);
        const offset=first?inset:(horizontal?W:H)-inset-extent;
        const remaining=span-extent;
        const start=first?inset+extent+gutter:pad;
        const art=horizontal?[offset,inset,extent,H-inset*2]:[inset,offset,W-2*inset,extent];
        const box=horizontal?[start,pad,remaining,H-2*pad]:[pad,start,W-2*pad,remaining];
        const aligned=horizontal?(c.align==='center'?'center':c.align==='right'?'right':'left'):
             (c.align==='auto'?((dual||large||display)?'center':'left'):c.align);
        const [x,y,w,h]=box;
        const layouts=[];
        const group=pack(all,x,y,w,h,aligned,horizontal?.5:(first?.35:.65));
        if(group)layouts.push([group]);
        const prefix=all.filter(k=>k==='eyebrow'||k==='title');
        const body=all.filter(k=>!prefix.includes(k));
        if(!horizontal&&body.length&&w/h>2.2){
          for(const f of [.47,.58,.67]){
            const a=Math.round((w-gutter)*f);
            const splitAlign=intent&&c.align!=='auto'?c.align:'left';
            const title=pack(prefix,x,y,a,h,splitAlign,.5);
            const copy=pack(body,x+gutter+a,y,w-gutter-a,h,splitAlign,.5);
            if(title&&copy)layouts.push([title,copy]);
          }
        }
        for(const list of layouts){
          const item={boxes:{art},font:{},css:{},lines:{}};
          for(const line of list)for(const key of ['boxes','font','css','lines'])Object.assign(item[key],line[key]);
          const r=art[2]/art[3], area=art[2]*art[3]/W/H;
          const value=list.reduce((s,m)=>s+m.value,0)-1.32*Math.abs(Math.log(r/aspect))-
             2.35*Math.abs(share-desired)+.72*area+.13*(list.length-1)
             -(dual&&r<1.13?1.2:0);
          out.push({...item,value,direction:side,captionSplit:list.length>1});
        }
      }
    }
    const sides=['north','west','south','east'];
    if(!modern)return sides.flatMap(s=>out.filter(t=>t.direction===s).sort((a,b)=>b.value-a.value).slice(0,2));
    const g=gutter, ww=W-2*pad,hh=H-2*pad;
    const head=all.filter(k=>k==='eyebrow'||k==='title');
    const body=all.filter(k=>!head.includes(k));
    // Solve two independent text runs around a shared art slot. Neither can
    // steal area from the other. The art remains in local SVG coordinates.
    function add(a,b,art,direction,family){
      if(!a||!b||Math.min(art[2],art[3])<.22*S)return;
      const item={boxes:{art},font:{},css:{},lines:{}};
      for(const k of ['boxes','font','css','lines'])Object.assign(item[k],a[k],b[k]);
      const fraction=art[2]*art[3]/(W*H);
      const ratio=art[2]/art[3];
      const value=a.value+b.value+.72*fraction-1.32*Math.abs(Math.log(ratio/aspect))
          -2.35*Math.abs(fraction-desired*.84)-(dual&&ratio<1.13?1.2:0);
      out.push({...item,value,direction,family,captionSplit:true});
    }
    if(body.length){
      const align=c.align==='auto'?'center':c.align;
      for(const f of [.14,.2,.26,.32]){
        const ht=Math.round(hh*f);
        const title=pack(head,pad,pad,ww,ht,align,.65);
        for(const ratio of [.105,.15,.215]){
          const bh=Math.round(hh*ratio);
          const footer=pack(body,pad,H-pad-bh,ww,bh,align,.35);
          // Extend art only into unused exterior insets. Text and its gutter stay put.
          const trim=intent&&c.bleed?0:pad;
          add(title,footer,[trim,pad+ht+g,W-2*trim,hh-ht-bh-2*g],'middle','sandwich');
        }
        const rh=hh-ht-g;
        for(const p of [.58,.68,.76]){
          const width=Math.round((ww-g)*p);
          for(const start of [false,true]){
            const sideAlign=intent&&c.align!=='auto'?c.align:'left';
            const cap=pack(body,start?pad+width+g:pad,pad+ht+g,ww-width-g,rh,sideAlign,.5);
            const extra=intent&&c.bleed?pad:0;
            add(title,cap,[start?pad-extra:W-pad-width,pad+ht+g,width+extra,rh+extra],start?'lower-left':'lower-right','masthead');
          }
        }
      }
    }
    // Score actual line boundaries. No extra spaces, <br>s or text rewriting.
    for(const p of out){
      p.family??=p.captionSplit?'split':(['north','south'].includes(p.direction)?'stack':'columns');
      p.word_splits=0;
      for(const k of all){
        if(p.lines[k]<2||!/[\u2e80-\u9fff]/u.test(c[k]))continue;
        node.style.cssText=p.css[k]+';position:absolute;top:0;left:0;width:'+p.boxes[k][2]+'px;font-size:'+p.font[k]+'px;height:auto;';
        node.textContent=c[k];
        const range=document.createRange();
        for(const span of segmenter.segment(c[k])){
          if(!span.isWordLike || span.segment.length<2)continue;
          range.setStart(node.firstChild,span.index);
          range.setEnd(node.firstChild,span.index+span.segment.length);
          if(new Set([...range.getClientRects()].map(r=>Math.round(r.top))).size>1)p.word_splits++;
        }
      }
      const a=p.boxes.art,r=a[2]/a[3];
      p.value-=1.05*Math.abs(Math.log(r/aspect))+.16*Math.max(0,p.lines.title-2);
      if(large||dual)p.value+=1.85*a[2]*a[3]/(W*H);
      if(p.font.lead && p.font.title<p.font.lead*1.45)p.value-=.7;
      if(typed){
        p.type=c.cast;
        p.value-=.22*c.cast.rank + (c.cast.missing?.length ? .55:0);
        if(intent && p.lines.lead) p.value-=.10*Math.max(0,p.lines.lead-2);
        if(c.cast.emphasis && p.lines.title<=3)p.value+=.12;
        if(p.lines.title>=4&&c.focus!=="type")p.value-=.32;
      }
    }
    return [...new Set(out.map(p=>p.direction))].flatMap(s=>out.filter(t=>t.direction===s)
      .sort((a,b)=>b.value-a.value+1.25*(a.word_splits-b.word_splits)).slice(0,2));
  }
  return concepts.map(options);
}
(async()=>{
 const browser=await chromium.launch({headless:true});
 try{
   const page=await browser.newPage();
   await page.route('**/*',r=>r.abort());
   process.stdout.write(JSON.stringify(await page.evaluate(fit,payload)));
 }finally{await browser.close();}
})().catch(e=>{console.error(e.message);process.exitCode=1;});
