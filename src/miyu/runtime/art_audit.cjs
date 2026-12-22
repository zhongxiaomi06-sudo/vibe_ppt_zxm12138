"use strict";
// The 0.8 evaluator checks layer extents. Also check lettering *inside* each art slot.
const path=require("node:path"),fs=require("node:fs");
const root=path.resolve(__dirname,"../../..");
const {chromium}=require(require.resolve("playwright",{paths:[
    process.cwd(),path.join(root,"experiments/latin-ui"),path.join(root,"out/v7/vendor")
]}));
const pages=JSON.parse(fs.readFileSync(0,"utf8"));
async function audit(browser,p) {
  const [width,height]=p.size;
  const page=await browser.newPage({viewport:{width,height}});
  await page.route("**/*",r=>r.abort());
  try {
    // Input is always a verified, generated document with the offline policy.
    await page.setContent(p.html);
    await page.evaluate(()=>document.fonts.ready);
    return await page.evaluate(wantBounds=>{
      const box=e=>{const r=e.getBoundingClientRect();return [r.x,r.y,r.width,r.height]};
      const map={visual:"art",title:"title",subtitle:"lead",meta:"eyebrow",source:"note"};
      const boxes=Object.fromEntries([...document.querySelectorAll('main > [data-role]')].map(n=>[map[n.dataset.role], box(n)]));
      const [x,y,w,h]=boxes.art;
      const tags=[...document.querySelectorAll("figure svg text")].filter(n=>!n.closest("defs,mask,clipPath,pattern,symbol")&&n.textContent.trim());
      const labels=tags.map(box);
      const problems=[];
      // A small repeated heading over an otherwise blank field is not illustration.
      // Exempt expressive display type and original graphics, including open line art.
      const normal=s=>(s||"").normalize("NFKC").toLowerCase().replace(/\s+/g,"");
      const heading=normal(document.querySelector('main > div[data-role="title"]')?.textContent);
      if(heading && tags.length && heading===normal(tags.map(n=>n.textContent).join(""))){
        const marks=[...document.querySelectorAll("figure svg :is(path,circle,ellipse,line,polygon,polyline,image,use,rect)")].filter(n=>!n.closest("defs,mask,clipPath,pattern,symbol"));
        const onlyBackground=marks.length===0 || (marks.length===1 && marks[0].localName==="rect" &&
          box(marks[0])[2]>=.98*w && box(marks[0])[3]>=.98*h);
        const area=labels.reduce((sum,[,,a,b])=>sum+a*b,0);
        if(onlyBackground && area<.12*w*h)problems.push(["repeated_title_only"]);
      }
      const loadedFaces=[...document.fonts].filter(f=>f.family.startsWith("my-") && f.status==="loaded").map(f=>f.family.slice(3)).sort();
      for(const f of document.fonts){
        if(f.family.startsWith("my-")&&f.status==="error")problems.push(["unavailable_font",f.family]);
      }
      const warnings=[];
      labels.forEach(([a,b,c,d],i)=>{
         if(a<x-1||b<y-1||a+c>x+w+1||b+d>y+h+1)problems.push(["label_outside_picture",i]);
         if(d<Math.min(innerWidth,innerHeight)*.013)warnings.push(["fine_label",i]);
         if(tags[i].closest('[transform*="rotate"]'))return;
         for(let j=0;j<i;j++){
           if(tags[j].closest('[transform*="rotate"]'))continue;
           const [u,v,s,t]=labels[j];
           const overlap=Math.max(0,Math.min(a+c,u+s)-Math.max(a,u))*Math.max(0,Math.min(b+d,v+t)-Math.max(b,v));
           if(overlap>.20*Math.min(c*d,s*t))problems.push(["overlapping_labels",j,i]);
         }
      });
      // Read whole text blocks only. Metadata, invisible glyphs and display:none
      // cannot substitute for a required label on the rendered proof.
      const shown=n=>{
        const [a,b,c,d]=box(n);
        if(c<=0||d<=0||a+c<=0||b+d<=0||a>=innerWidth||b>=innerHeight)return false;
        for(let p=n;p;p=p.parentElement){
          const s=getComputedStyle(p);
          // A partially masked line may show unrelated words only.
          if(s.clipPath!=="none"||s.maskImage!=="none")return false;
          if(s.display==="none"||s.visibility!=="visible"||+s.opacity===0||
             p.getAttribute("aria-hidden")==="true"||p.hidden)return false;
        }
        const s=getComputedStyle(n);
        const transparent=x=>!x||x==="none"||x==="transparent"||/rgba\(.*?,\s*0\)$/.test(x);
        return n instanceof SVGElement?
          ((!transparent(s.fill)&&+s.fillOpacity>0)||(!transparent(s.stroke)&&+s.strokeOpacity>0&&parseFloat(s.strokeWidth)>0)):
          !transparent(s.color);
      };
      const copy=[...document.querySelectorAll("main > div[data-role]")].filter(shown).map(n=>n.innerText);
      const visible=tags.filter(n=>shown(n)&&!n.closest("marker")&&
        [...n.querySelectorAll("tspan")].every(shown)).map(n=>{
          const walker=document.createTreeWalker(n,NodeFilter.SHOW_TEXT);
          let text="";
          while(walker.nextNode())if(!walker.currentNode.parentElement.closest("title,desc,metadata"))
            text+=walker.currentNode.nodeValue;
          return text;
      });
      const feedback={};
      if(wantBounds && problems.length){
        const ids=new Set(problems.slice(0,8).flatMap(p=>p.slice(1)).filter(Number.isInteger));
        const matrix=document.querySelector("figure svg")?.getScreenCTM()?.inverse();
        if(matrix){
          feedback.bounds={};
          for(const id of ids){
            const [a,b,w,h]=labels[id];
            const start=new DOMPoint(a,b).matrixTransform(matrix);
            const end=new DOMPoint(a+w,b+h).matrixTransform(matrix);
            const rect=[start.x,start.y,end.x-start.x,end.y-start.y];
            if(rect.every(Number.isFinite))feedback.bounds[id]=rect.map(v=>Math.round(v*10)/10);
          }
        }
      }
      return {boxes,problems,warnings,labels:labels.length,loadedFaces,blocks:{copy,labels:visible},...feedback};
    },Boolean(p.label_bounds));
  }finally{await page.close()}
}
(async()=>{
 const browser=await chromium.launch({headless:true});
 try {
   const result=[];
   for(const p of pages)result.push(await audit(browser,p));
   process.stdout.write(JSON.stringify(result));
 }finally{await browser.close();}
})().catch(e=>{console.error(e.message);process.exitCode=1})
