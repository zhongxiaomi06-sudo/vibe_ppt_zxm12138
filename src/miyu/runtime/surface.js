/* Browser-only layout checks. Never send DOM content off the page. */
;(function () {
  "use strict";
  const api = window.Miyu ??= {};
  if (api.audit?.version === "surface/1") return;

  const controls = 'button,input,select,textarea,summary,a[href],[role="button"],[role="tab"],[data-hit]';
  let paused = false, scheduled = false;
  const applied = [];
  const round = n => Math.round(100 * n) / 100;

  function texture(w, h, paint) {
    if (![w, h].every(n => Number.isInteger(n) && n > 0 && n <= 8192) || w * h > 2 ** 24)
      throw new RangeError("Invalid texture dimensions");
    if (typeof paint !== "function") throw new TypeError("Expected a 2D paint callback");
    const c = document.createElement("canvas");
    c.width = w;
    c.height = h;
    const context = c.getContext("2d");
    if (!context) throw new Error("Canvas 2D unavailable");
    paint(context, w, h);
    return c;
  }

  // Deliberately decline unsupported color spaces, blended layers and images.
  function luminance(color) {
    const m = /^rgb\((\d+),\s*(\d+),\s*(\d+)\)$/.exec(color);
    if (!m) return null;
    const [r,g,b] = m.slice(1).map(v => {
      const s = Number(v) / 255;
      return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  }

  function contrast(el, style) {
    const fg = luminance(style.webkitTextFillColor || style.color);
    if (fg == null || style.textShadow !== "none") return null;
    let bg = null;
    for (let p = el; p; p = p.parentElement) {
      const s = getComputedStyle(p);
      if (s.opacity !== "1" || s.filter !== "none" || s.mixBlendMode !== "normal") return null;
      if (bg != null) continue;
      if (s.backgroundImage !== "none") return null;
      if (s.backgroundColor === "rgba(0, 0, 0, 0)") continue;
      bg = luminance(s.backgroundColor);
      if (bg == null) return null;
      // A sibling layer (e.g. 3D canvas) may obscure the ancestor's background.
      if (p !== el) {
        const r = el.getBoundingClientRect();
        for (const layer of document.elementsFromPoint(r.x+r.width/2, r.y+r.height/2)) {
          if (layer === p) break;
          if (!layer.contains(el) && !el.contains(layer)) return null;
        }
      }
    }
    return bg == null ? null : (Math.max(fg,bg)+0.05) / (Math.min(fg,bg)+0.05);
  }

  function excess(el) {
    const s = getComputedStyle(el);
    const x = el.clientWidth && !/^(auto|scroll)$/.test(s.overflowX)
      ? el.scrollWidth - el.clientWidth : 0;
    const y = el.clientHeight && !/^(auto|scroll)$/.test(s.overflowY)
      ? el.scrollHeight - el.clientHeight : 0;
    return Math.max(0,x,y);
  }

  function visible(el) {
    if (el.checkVisibility) return el.checkVisibility({checkOpacity:true,checkVisibilityCSS:true});
    if (getComputedStyle(el).visibility !== "visible") return false;
    for (let p = el; p; p = p.parentElement) if (!Number(getComputedStyle(p).opacity)) return false;
    return true;
  }

  function matchesPatch(p) {
    return p.el.style.getPropertyValue(p.property) === p.to &&
      p.el.style.getPropertyPriority(p.property) === p.priority;
  }

  function inspect() {
    const viewport = {width:document.documentElement.clientWidth, height:window.innerHeight};
    const checked = {text:0, controls:0, contrast:0, unknownContrast:0};
    const issues = [], buttons = [], nodes = new Map();
    const elements = document.querySelectorAll("body,body *");
    const add = (kind,target,amount,extra) => issues.push({kind,target,amount:round(amount),...extra});
    for (let i = 0; i < elements.length; i++) {
      if (i >= 4096 || buttons.length >= 128 || issues.length >= 512) {
        add("limit","document",1);
        break;
      }
      const el = elements[i];
      if (!(el instanceof HTMLElement) || el.matches("canvas,script,style,noscript,template")) continue;
      const isControl = el.matches(controls) && !el.matches(":disabled") && !el.closest("[inert]");
      const text = el.hasAttribute("data-fit") ||
        Array.prototype.some.call(el.childNodes, n => n.nodeType === 3 && n.nodeValue.trim());
      if ((!isControl && !text) || !visible(el)) continue;
      const r = el.getBoundingClientRect();
      if (!r.width || !r.height) continue;
      const target = el.id && document.getElementById(el.id) === el
        ? "#" + CSS.escape(el.id) : el.localName + "@" + i;
      nodes.set(target, el);
      const s = getComputedStyle(el);
      const edge = Math.max(-r.left, r.right - viewport.width);
      if (edge > 1) add("viewport",target,edge);
      if (text) {
        checked.text++;
        const overflow = excess(el);
        if (overflow > 1) add("overflow",target,overflow);
        const ratio = contrast(el,s);
        if (ratio == null) checked.unknownContrast++;
        else {
          checked.contrast++;
          const px = parseFloat(s.fontSize);
          const threshold = px >= 24 || (px >= 18.667 && Number(s.fontWeight) >= 700) ? 3 : 4.5;
          if (ratio < threshold) add("contrast",target,threshold-ratio,{ratio:round(ratio),threshold});
        }
      }
      if (!isControl || s.pointerEvents === "none") continue;
      checked.controls++;
      const need = Math.max(24, Math.min(64, Number(el.dataset.hit) || 24));
      const short = need - Math.min(r.width,r.height);
      if (short > 0.25) add("hit",target,short,{need});
      for (const other of buttons) {
        if (other.el.contains(el)) continue;
        const b = other.r;
        const dx = Math.min(r.right,b.right) - Math.max(r.left,b.left);
        const dy = Math.min(r.bottom,b.bottom) - Math.max(r.top,b.top);
        if (Math.min(dx,dy) > 1) add("collision",target,dx*dy,{other:other.target});
      }
      buttons.push({el,target,r});
    }
    const changes = applied.filter(p => p.el.isConnected && matchesPatch(p))
      .map(({target,property,from,to}) => ({target,property,from,to}));
    return {nodes, report:{version:"surface/1", viewport, checked, issues, changes}};
  }
  function audit() { return inspect().report; }
  audit.version = "surface/1";

  function restore(patches) {
    for (const p of patches.reverse()) {
      if (!matchesPatch(p)) continue;
      if (p.from) p.el.style.setProperty(p.property,p.from,p.priority);
      else p.el.style.removeProperty(p.property);
      if (p.clean && !p.el.style.length) p.el.removeAttribute("style");
    }
    patches.length = 0;
  }

  function trial(el, issue, patches) {
    const style = getComputedStyle(el);
    if (style.transitionDuration.split(",").some(t => parseFloat(t) > 0) ||
        style.animationName !== "none") return;
    function set(property,px) {
      let p = patches.find(p => p.property === property);
      if (!p) {
        p = {el, target:issue.target, property, from:el.style.getPropertyValue(property),
          priority:el.style.getPropertyPriority(property), clean:!el.hasAttribute("style")};
        patches.push(p);
      }
      el.style.setProperty(property,px+"px",p.priority);
      p.to = el.style.getPropertyValue(property);
    }
    if (issue.kind === "hit" && el.hasAttribute("data-hit")) {
      const r = el.getBoundingClientRect();
      const size = Number(el.dataset.hit || 24);
      if (!(size >= 24 && size <= 64)) return;
      if (r.width < size) set("min-width",size);
      if (r.height < size) set("min-height",size);
    }
    if (issue.kind === "overflow" && el.hasAttribute("data-fit")) {
      let lo = Number(el.dataset.fit || 12), hi = parseFloat(style.fontSize);
      if (!(lo >= 10 && lo < hi)) return;
      set("font-size",lo);
      if (excess(el) > 1) return;
      // Seek the largest readable size satisfying both dimensions.
      for (let i=0; i<12 && hi-lo > 0.25; i++) {
        const mid = (lo+hi)/2;
        set("font-size",mid);
        if (excess(el) <= 1) lo = mid;
        else hi = mid;
      }
      set("font-size",lo);
    }
  }

  const key = i => JSON.stringify([i.kind,i.target,i.other]);
  function improves(before,after,goal) {
    const old = new Map(before.issues.map(i => [key(i), i.amount]));
    return after.checked.controls === before.checked.controls &&
      after.checked.text === before.checked.text &&
      after.checked.unknownContrast <= before.checked.unknownContrast &&
      after.issues.every(i => key(i) !== key(goal) && old.get(key(i)) >= i.amount);
  }

  function repair() {
    paused = false;
    restore(applied);
    let result = inspect(), attempts = 0;
    if (result.report.issues.some(i => i.kind === "limit")) return result.report;
    for (const goal of result.report.issues) {
      const el = result.nodes.get(goal.target);
      if (!el || !el.matches("[data-fit],[data-hit]") || !["hit","overflow"].includes(goal.kind)) continue;
      if (!result.report.issues.some(i => key(i) === key(goal))) continue;
      if (++attempts > 16) break;
      const patches = [];
      try {
        trial(el, goal, patches);
        if (!patches.length) continue;
        const next = inspect();
        if (improves(result.report,next.report,goal)) {
          applied.push(...patches);
          patches.length = 0;
          result = next;
        }
      } finally {
        restore(patches);
      }
    }
    return audit();
  }

  function undo() {
    paused = true;
    restore(applied);
    return audit();
  }

  function queue() {
    if (scheduled || paused || window.MIYU_PASSIVE) return;
    scheduled = true;
    requestAnimationFrame(() => {
      scheduled = false;
      if (!paused && !window.MIYU_PASSIVE) repair();
    });
  }

  Object.assign(api,{audit,repair,undo,texture});
  function start() {
    if (document.fonts) document.fonts.ready.then(queue);
    else queue();
  }
  if (document.readyState === "loading")
    document.addEventListener("DOMContentLoaded",start,{once:true});
  else start();
  window.addEventListener("resize",queue);
})();
