"use strict";
// One local render batch, one fresh browser. No file:// documents or author JS.
const path = require("node:path");
const fs = require("node:fs");
const root = path.resolve(__dirname, "../../..");
const {chromium} = require(require.resolve("playwright",{paths:[
  process.cwd(),path.join(root,"experiments/latin-ui"),path.join(root,"out/v7/vendor")
]}));
const { source, width, height, plans, roles, directory }=JSON.parse(fs.readFileSync(0,"utf8"));
const policy="default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:; base-uri 'none'; form-action 'none'; frame-src 'none'; object-src 'none'; script-src 'none'";
const url="https://miyu.invalid/";
const write=(i,tail,data)=>fs.writeFileSync(path.join(directory,i+tail),data,{flag:"wx"});

function place({plan,roles,policy}) {
  if(document.querySelector("script,iframe,frame,object,embed,base,link,form,foreignObject,animate,animateMotion,animateTransform,set,meta[http-equiv=refresh i]"))
    throw Error("active content");
  const all=document.querySelectorAll("*");
  if(all.length>6000)throw Error("document limit");
  for(const el of all)for(const a of el.attributes) {
    if(/^on/i.test(a.name)||/^(src|xlink:href|href|poster|action|srcset)$/i.test(a.name)&&
      !/^(#|data:image\/(?:png|jpeg|webp|gif);base64,)/i.test(a.value))throw Error("external resource");
  }
  {
    // Collapse only our exact policy. A stricter author policy must survive,
    // and a lookalike marker must never suppress the mandatory offline policy.
    for(const old of document.head.querySelectorAll('meta[data-miyu-policy][http-equiv="Content-Security-Policy" i]')){
      if(old.content===policy)old.remove();
    }
    const m=document.createElement("meta");
    m.setAttribute("http-equiv","Content-Security-Policy");m.content=policy;
    m.setAttribute("data-miyu-policy","");document.head.prepend(m);
  }
  const main=document.querySelector('main');
  if(!main||document.querySelectorAll('main').length!==1)throw Error("one main required");
  const els=[...main.children].filter(el=>!el.matches("style,defs,template"));
  if(!els.length||els.length>64)throw Error("layer count");
  const root=main.getBoundingClientRect();
  const roleOf=e=> {
    const role=e.getAttribute("data-role");
    if(roles.includes(role))return role;
    if(e.matches("h1"))return "title";
    if(e.matches("h2,h3"))return "subtitle";
    if(e.matches("figure,img,svg,picture"))return "visual";
    if(e.matches("footer,small"))return "source";
    return e.textContent.trim()?"body":"decor";
  };
  const rect=b=>({x:b.x,y:b.y,w:b.width,h:b.height});
  const orig=els.map((e,i)=>{
    const css=getComputedStyle(e), role=roleOf(e);
    const tilt=css.transform!=="none"&&(!css.transform.startsWith("matrix(")||
      new DOMMatrix(css.transform).b!==0||new DOMMatrix(css.transform).c!==0);
    const rich=e.matches("svg,figure,img,picture")||!!e.querySelector("svg,img,table,figure,canvas,ul,ol,div,section,p,h1,h2,h3");
    const graphic=rich||["visual","brand","decor","background"].includes(role);
    const measuredRole=rich&&!e.innerText?.trim()&&!["visual","brand","decor","background"].includes(role)?"visual":role;
    const fixed=!!(e.closest("[data-lock]")||e.querySelector("[data-lock]"))||role==="background"||tilt||!(e instanceof HTMLElement);
    return {id:"n"+i,role:measuredRole,graphic,fixed,box:rect(e.getBoundingClientRect()),font:parseFloat(css.fontSize),
      line:parseFloat(css.lineHeight),text:e.textContent,auto:e.hasAttribute('data-auto')};
  });
  if(Object.keys(plan).length && getComputedStyle(main).position==="static")main.style.position="relative";
  for(let i=0;i<els.length;i++){
    const e=els[i],a=orig[i],p=plan[a.id];
    if(!p||a.fixed)continue;
    const set=(k,val)=>e.style.setProperty(k,String(val),"important");
    if(p.box){
      const b=p.box;
      if(!a.graphic||a.box.w*a.box.h>0){
        set("position","absolute");set("inset","auto");set("margin","0");
        set("transform","none");set("translate","none");set("scale","none");
        set("box-sizing","border-box");set("max-width","none");set("max-height","none");
        set("min-height","0");set("min-width","0");
        let ratio=1;
        if(a.graphic){
          ratio=Math.min(b.w/a.box.w,b.h/a.box.h);
          set("transform-origin","0 0");set("transform","scale("+ratio+")");
        }
        set("width",(a.graphic?a.box.w:b.w)+"px");
        set("height",(a.graphic?a.box.h:b.h)+"px");
        if(!a.graphic&&p.font>0){
          set("font-size",p.font+"px");
          if(a.font&&a.line)set("line-height",Math.max(1.02,Math.min(1.85,a.line/a.font)));
          if(p.align)set("text-align",p.align);
          if(p.wrap){
            const ws=getComputedStyle(e).whiteSpace;
            if(ws==="nowrap")set("white-space","normal");
            if(ws==="pre")set("white-space","pre-wrap");
            set("overflow-wrap","anywhere");
          }
        }
        const r=e.getBoundingClientRect();
        // Correct for the actual containing block, including borders and offsets.
        set("left","0");set("top","0");
        const z=e.getBoundingClientRect();
        set("left",(b.x+(b.w-r.width)/2-z.x)+"px");set("top",(b.y+(b.h-r.height)/2-z.y)+"px");
      }
    }
    if(p.color&&!a.graphic) { set("color",p.color);set("-webkit-text-fill-color",p.color); }
    if(p.labelHalo){
      const owners=[e,...e.querySelectorAll("*")];
      for(const [k,color] of Object.entries(p.labelHalo)){
        const owner=owners[Number(k)];
        if(!owner?.matches("svg text,svg tspan")||owner.closest("[data-lock]")) continue;
        owner.style.setProperty("paint-order","stroke fill","important");
        owner.style.setProperty("stroke",color,"important");
        owner.style.setProperty("stroke-linejoin","round","important");
        owner.style.setProperty("stroke-width","0.38em","important");
      }
    }
    if(p.runColors){
      const owners=[e,...e.querySelectorAll("*")];
      for(const [k,color] of Object.entries(p.runColors)){
        const owner=owners[Number(k)];
        if(!owner || owner.closest("[data-lock]"))continue;
        if(owner instanceof SVGElement){
          if(owner.matches("text,tspan,textPath"))owner.style.setProperty("fill",color,"important");
        }else{
          owner.style.setProperty("color",color,"important");
          if(getComputedStyle(owner).color!==getComputedStyle(owner).webkitTextFillColor)
            owner.style.setProperty("-webkit-text-fill-color",color,"important");
        }
      }
    }
    e.removeAttribute("data-auto");
  }
  // Match quality_layout.propose: fixed anchors are measured, not searched.
  // The independent 64-layer limit still applies to the entire scene.
  if(orig.filter(a=>!a.fixed&&!["decor","background"].includes(a.role)).length>32)throw Error("content limit");
  let ranges=0;
  const fragments=[];
  // A DOM range describes font ascent and descent, not the outlines. Only
  // tighten single-run display type when Canvas and DOM agree on the font
  // metrics. Leave wrapped runs, rotations, clipped type and effects alone.
  const meter=document.createElement("canvas").getContext("2d");
  function displayInk(e,s,text,rects) {
    if(!meter||rects.length!==1||parseFloat(s.fontSize)<40||
      s.writingMode!=="horizontal-tb"||s.overflowY!=="visible"||
      s.textTransform!=="none"||s.textShadow!=="none"||s.textDecorationLine!=="none"||
      parseFloat(s.webkitTextStrokeWidth)>0||s.rotate!=="none"||s.scale!=="none"||
      text.length>512||!text.trim())return false;
    for(let p=e;p&&p!==document.body;p=p.parentElement){
      const style=getComputedStyle(p);
      if(style.transform!=="none"){
        const m=new DOMMatrix(style.transform);
        if(!m.is2D||m.b||m.c||m.d!==1)return false;
      }
      if(style.rotate!=="none"||style.scale!=="none"||style.overflowY!=="visible")return false;
      if(p===main.parentElement||p.parentElement===main)break;
    }
    meter.font="10px sans-serif";
    meter.font=s.fontStyle+" "+s.fontWeight+" "+s.fontSize+" "+s.fontFamily;
    const m=meter.measureText(text), r=rects[0];
    const ascent=m.fontBoundingBoxAscent, descent=m.fontBoundingBoxDescent;
    const top=Math.floor(ascent-m.actualBoundingBoxAscent)-1;
    const end=Math.ceil(ascent+m.actualBoundingBoxDescent)+1;
    if(Math.abs(ascent+descent-r.height)>1.5||!Number.isFinite(top+end)||
      end-top<r.height*.35||top<0||end>r.height)return false;
    r.y+=top;r.height=end-top;
    return true;
  }
  const before=els.map((e,i)=>{
    const a=orig[i],s=getComputedStyle(e),b=rect(e.getBoundingClientRect());
    const hidden=!e.checkVisibility({checkOpacity:true,checkVisibilityCSS:true});
    const lettering=!["visual","brand","decor","background"].includes(a.role);
    const ink=[],text=lettering?e.textContent.trim():"";
    let measured=true;
    if(!hidden && !["background","decor"].includes(a.role)) {
      const owners=new Map([e,...e.querySelectorAll("*")].map((el,i)=>[el,i]));
      const w=document.createTreeWalker(e,NodeFilter.SHOW_TEXT);
      while(w.nextNode()){
        const n=w.currentNode;
        if(!n.nodeValue.trim()||n.parentElement.closest("style,script,title,desc,defs,template"))continue;
        const item=getComputedStyle(n.parentElement);
        if(item.visibility!=="visible"||item.display==="none")continue;
        const svg=n.parentElement instanceof SVGElement;
        const fill=svg?item.fill:(item.webkitTextFillColor||item.color);
        const rgb=/^rgb\((\d+), (\d+), (\d+)\)$/.exec(fill);
        const color=rgb&&item.opacity==="1"&&s.opacity==="1"&&item.textShadow==="none"?
          "#"+rgb.slice(1).map(v=>(+v).toString(16).padStart(2,"0")).join(""):"";
        const r=document.createRange();r.selectNodeContents(n);
        let paint=null;
        const rects=[...r.getClientRects()];
        if(svg||!lettering||!displayInk(n.parentElement,item,n.nodeValue,rects))measured=false;
        for(const q of rects){
          if(q.width<0.3||q.height<0.3)continue;
          // Chromium gives preserved spaces their own rectangles. Join only
          // touching runs on the same line of this one styled text node.
          if(paint && Math.abs(paint.y-q.y)<.5 && q.left<=paint.x+paint.w+1 && q.right>=paint.x-1){
            const x=Math.min(paint.x,q.left);
            paint.w=Math.max(paint.x+paint.w,q.right)-x;paint.x=x;
          }else{
            if(fragments.length>=1024)throw Error("text limit");
            paint=rect(q);
            fragments.push({id:a.id,owner:owners.get(n.parentElement),svg,color,font:parseFloat(item.fontSize)||0,bold:Number(item.fontWeight)>=600,box:paint});
          }
          if(!lettering)continue;
          const last=ink.at(-1);
          if(last&&Math.abs(last.y+last.h/2-q.y-q.height/2)<Math.min(q.height,last.h)*.35&&q.x-last.x-last.w<q.height*.8&&q.x>=last.x){
            last.w=Math.max(last.w,q.right-last.x);
            const top=Math.min(last.y,q.y);
            last.h=Math.max(last.y+last.h,q.bottom)-top;last.y=top;
          }else ink.push(rect(q));
        }
      }
    }
    ranges+=ink.length;
    if(ink.length>512||ranges>1024)throw Error("text limit");
    const rgb=/^rgb\((\d+), (\d+), (\d+)\)$/.exec(s.webkitTextFillColor||s.color);
    const color=rgb&&!e.querySelector("*")&&s.opacity==="1"&&s.textShadow==="none"?
      "#"+rgb.slice(1).map(v=>(+v).toString(16).padStart(2,"0")).join(""):"";
    const excursion=e instanceof HTMLElement?Math.max(0,e.scrollWidth-e.clientWidth,e.scrollHeight-e.clientHeight):0;
    // A short line box need not clip a glyph. Tight display leading and
    // italic overhang are safe only for visible overflow within the canvas.
    const leading=parseFloat(s.lineHeight),em=parseFloat(s.fontSize);
    const safeLeading=s.overflowY==="visible" && leading<em*1.13 &&
      e.scrollWidth<=e.clientWidth+1 && excursion<em*.15 &&
      ink.every(r=>r.y>=0&&r.y+r.h<=root.bottom);
    const openDisplay=measured && ink.length===1 && s.overflowY==="visible" &&
      e.scrollWidth<=e.clientWidth+1 && leading<=em*1.4 && excursion<=em*.30 &&
      ink[0].y>=root.top && ink[0].y+ink[0].h<=root.bottom && !a.graphic;
    const clipped=safeLeading||openDisplay?0:excursion;
    const group=e.getAttribute("data-group")||"";
    if(group.length>96)throw Error("group size");
    const font=lettering?parseFloat(s.fontSize)||0:0;
    const borders=["Top","Right","Bottom","Left"].map(side=>{
      const v=s["border"+side+"Color"];
      const clear=v==="transparent"||(v.startsWith("rgba(")&&v.endsWith(", 0)"));
      return (!hidden && !clear)?parseFloat(s["border"+side+"Width"])||0:0;
    });
    return {id:a.id,box:hidden?{...b,w:0,h:0}:b,role:a.role,text,group,font,
      borders,
      bold:Number(s.fontWeight)>=600,locked:a.fixed,overflow:clipped<=1||a.graphic?0:clipped,ink,
      lines:ink.length,color,align:s.textAlign==="center"?"center":["right","end"].includes(s.textAlign)?"right":"left"};
  });
  // Forcing standards mode on a quirks document changes percentage heights.
  // Retain legacy public/system identifiers for limited-quirks layout as well.
  let doctype="";
  if(document.compatMode!=="BackCompat"){
    const d=document.doctype;
    doctype=d&&d.name==="html"&&!/[<>"]/.test(d.publicId+d.systemId)
      ?new XMLSerializer().serializeToString(d)+"\n":"<!doctype html>\n";
  }
  return {nodes:before,auto:orig.filter((o,i)=>els[i].hasAttribute("data-auto")).map(o=>o.id),
    fragments,canvas:rect(root),html:doctype+document.documentElement.outerHTML};
}

(async()=>{
 const browser=await chromium.launch({headless:true});
 try {
  const ctx=await browser.newContext({viewport:{width,height},deviceScaleFactor:1,
    locale:"zh-CN",timezoneId:"UTC",offline:true,javaScriptEnabled:false,
    serviceWorkers:"block",acceptDownloads:false,reducedMotion:"reduce"});
  await ctx.route("**/*",r=>r.request().url()===url&&r.request().isNavigationRequest()?
    r.fulfill({body:source,contentType:"text/html; charset=utf-8",headers:{"Content-Security-Policy":policy}}):r.abort());
  const page=await ctx.newPage();
  page.setDefaultTimeout(9000);
  for(const [i,plan] of plans.entries()){
    await page.goto(url);
    await page.evaluate(async()=>{
      const lock=document.createElement("style");
      lock.textContent="*,*::before,*::after{animation:none!important;transition:none!important;caret-color:transparent!important}";
      lock.setAttribute("data-miyu-freeze","");
      for(const old of document.head.querySelectorAll("style")){
        // Early exports included the exact same CSS without a marker.
        if(old.textContent===lock.textContent&&(!old.attributes.length||old.hasAttribute("data-miyu-freeze")))old.remove();
      }
      document.head.appendChild(lock);
      await document.fonts.ready;
      await Promise.all([...document.images].map(e=>e.decode()));
    });
    const obs=await page.evaluate(place,{plan,roles,policy});
    const {html,...report}=obs;
    write(i,".html",html);
    write(i,".json",JSON.stringify(report));
    write(i,".png",await page.screenshot({animations:"disabled"}));
    await page.evaluate(()=>{
      const style=document.createElement("style");
      style.textContent="main,main *{-webkit-text-fill-color:transparent!important;-webkit-text-stroke-color:transparent!important;text-shadow:none!important;text-decoration-color:transparent!important}";
      document.head.appendChild(style);
      // Repaired colors carry an inline !important. Hide actual lettering
      // at the same specificity, after exporting the candidate, for sampling.
      for (const el of document.querySelectorAll("main,main *")){
        if(el.matches("svg text,svg tspan,svg textPath")){
          el.style.setProperty("fill","transparent","important");
          // A stroke painted underneath the fill remains the actual backdrop.
          if(!getComputedStyle(el).paintOrder.startsWith("stroke"))
            el.style.setProperty("stroke","transparent","important");
        }
        if(!(el instanceof HTMLElement)) continue;
        for(const k of ["-webkit-text-fill-color","-webkit-text-stroke-color","text-decoration-color"])
          el.style.setProperty(k,"transparent","important");
        el.style.setProperty("text-shadow","none","important");
      }
    });
    write(i,"-under.png",await page.screenshot({animations:"disabled"}));
  }
 } finally{await browser.close()}
})().catch(e=>{console.error(e.message);process.exitCode=1;});
