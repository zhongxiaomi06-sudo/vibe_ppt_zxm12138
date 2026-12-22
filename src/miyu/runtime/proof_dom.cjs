// Executed in the page. No DOM mutation, no user text in the diagnostics.
module.exports = function measure(fixed) {
  const issues = [], seen = new Set();
  const w = innerWidth, h = innerHeight;
  const doc = document.documentElement;
  const selector = el => {
    const path = [];
    while (el && el.nodeType === 1 && path.length < 6) {
      if (el.id) { path.unshift("#" + CSS.escape(el.id)); break; }
      let index = 1, p = el;
      while ((p = p.previousElementSibling)) if (p.localName === el.localName) index++;
      path.unshift(el.localName + ":nth-of-type(" + index + ")");
      el = el.parentElement;
    }
    return path.join(">").slice(0, 350);
  };
  function note(kind, el, message, other, severity="error") {
    const target = selector(el), blocker = other ? selector(other) : null;
    const key = [kind,target,blocker].join("|");
    if (seen.has(key) || issues.length >= 100) return;
    seen.add(key);
    const r = el.getBoundingClientRect();
    issues.push({kind,target,severity,message,blocker,rect:[r.x,r.y,r.width,r.height].map(Math.round)});
  }
  const shown = el => el.checkVisibility({opacityProperty:true,visibilityProperty:true}) &&
    !el.closest("[inert]");
  const inView = r => r.width>1 && r.height>1 && r.right>1 && r.bottom>1 && r.left<w-1 && r.top<h-1;
  const modal = [...document.querySelectorAll(':modal,[aria-modal=true]')].filter(shown).at(-1);
  const scope = modal || document.body;
  const selectorList = 'a[href],button,input,select,textarea,summary,[role=button],[role=link],[role=tab],[role=checkbox],[tabindex]:not([tabindex="-1"])';
  if (doc.scrollWidth > doc.clientWidth + 1) {
    let wide = doc;
    for (const e of document.body.querySelectorAll("*")) {
      if (e.getBoundingClientRect().right >= doc.scrollWidth - 1 && shown(e)) wide = e;
    }
    note("width",wide,"页面横向超出 " + (doc.scrollWidth-doc.clientWidth) + " px");
  }
  if (fixed && doc.scrollHeight>h+1) note("height",doc,"固定画幅下方还有 " + (doc.scrollHeight-h) + " px");
  if (!scope.textContent.trim() && !scope.querySelector("img,svg,video,canvas,input,iframe"))
    note("empty",scope,"未发现可见内容，请设置 ready 等待界面就绪");
  for (const e of scope.querySelectorAll(selectorList)) {
    if (!shown(e) || e.matches(':disabled,[aria-disabled=true]')) continue;
    const r = e.getBoundingClientRect();
    if (!inView(r)) continue;
    let left=Math.max(0,r.left), right=Math.min(w,r.right), top=Math.max(0,r.top), bottom=Math.min(h,r.bottom);
    for(let a=e.parentElement;a && a!==doc;a=a.parentElement) {
      const css=getComputedStyle(a), box=a.getBoundingClientRect();
      if(css.overflowX!=="visible"){left=Math.max(left,box.left);right=Math.min(right,box.right);}
      if(css.overflowY!=="visible"){top=Math.max(top,box.top);bottom=Math.min(bottom,box.bottom);}
      if (a===scope) break;
    }
    if (right-left<3 || bottom-top<3) continue;
    const blocked=[];
    for (const fy of [.5,.22,.78]) for (const fx of [.5,.22,.78]) {
      const hit=document.elementFromPoint(left+(right-left)*fx,top+(bottom-top)*fy);
      if (!hit || e.contains(hit) || hit.closest("label")?.control===e) continue;
      blocked.push(hit);
    }
    if (blocked.length>=2) note("blocked",e,blocked.length+"/9 个采样点无法点击",blocked[0],blocked.length>=4?"error":"warning");
    if (Math.min(r.width,r.height)<24 && getComputedStyle(e).display!=="inline")
      note("target-size",e,"交互区域短边不足 24 px",null,"warning");
  }
  const walker=document.createTreeWalker(scope,NodeFilter.SHOW_TEXT);
  const range=document.createRange();
  let n, count=0;
  while((n=walker.nextNode())){
    const el=n.parentElement;
    if (!n.nodeValue.trim() || !el || el.closest("script,style,template,noscript,svg,textarea,option") || !shown(el)) continue;
    if (++count>4000) {note("limit",scope,"可检查文本超过 4000 个节点，请分区复核");break;}
    const box=el.getBoundingClientRect();
    if(!inView(box)) continue;
    range.selectNodeContents(n);
    const rects=[...range.getClientRects()].filter(inView);
    if (!rects.length) continue;
    for(let a=el; a && a!==doc; a=a.parentElement){
      const css=getComputedStyle(a);
      const cx=/^(hidden|clip)$/.test(css.overflowX), cy=/^(hidden|clip)$/.test(css.overflowY);
      if (!cx && !cy) continue;
      const b=a.getBoundingClientRect();
      if(b.width<=2 || b.height<=2) break;
      const cut=rects.some(r => (cx && (r.left<b.left-2 || r.right>b.right+2)) ||
        (cy && (r.top<b.top-3 || r.bottom>b.bottom+3)));
      if (cut) {
        const intentional=css.textOverflow==="ellipsis" || css.webkitLineClamp!=="none";
        note("text-clipped",el,intentional?"请确认有意省略的文字":"文字被裁切",a,intentional?"warning":"error");
        break;
      }
    }
  }
  if (issues.length===100) issues.push({kind:"limit",target:"body",severity:"error",message:"已达问题记录上限"});
  return {issues,scrollY:Math.round(scrollY),viewport:[w,h],checkedText:count,modal:modal?selector(modal):null};
};
