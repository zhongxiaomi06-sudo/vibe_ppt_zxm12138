#!/usr/bin/env node
"use strict";
// Trust boundary: only open trusted HTML in a new, offline, disposable Chromium context.
const path = require("node:path");
const fs = require("node:fs");
const crypto = require("node:crypto");
const root = path.resolve(__dirname, "..");
const paths = [process.cwd(),path.join(root,"experiments/latin-ui"),path.join(root,"out/v7/vendor")];
const {chromium} = require(require.resolve("playwright",{paths}));
const sha = buf => crypto.createHash("sha256").update(buf).digest("hex");
const origin = "https://preview.invalid";
const passive = fs.readFileSync(path.join(root,fs.existsSync(path.join(root,"runtime/surface.js"))?"runtime/surface.js":"src/miyu/runtime/surface.js"),"utf8");
const dimensions = {desktop:[1440,900],mobile:[390,844]};

function readSite(dir) {
  const files = new Map();
  for (const name of ["index.html","three.min.js","miyu.js"]) {
    const p = path.resolve(dir,name);
    if (name!=="index.html" && !fs.existsSync(p)) continue;
    const stat=fs.lstatSync(p);
    if (!stat.isFile() || stat.size>4000000) throw new Error("Invalid "+name);
    files.set("/"+name,fs.readFileSync(p));
  }
  return files;
}

async function load(browser, files, size) {
  const [width,height] = dimensions[size];
  const mobile = size==="mobile";
  const context = await browser.newContext({viewport:{width,height},deviceScaleFactor:1,
    isMobile:mobile, hasTouch:mobile, locale:"zh-CN",timezoneId:"Asia/Shanghai",
    offline:true, serviceWorkers:"block",acceptDownloads:true});
  const log={errors:[],blocked:0};
  await context.routeWebSocket("**/*",s=>{log.blocked++;s.close()});
  await context.route("**/*",async r=>{
    const url=new URL(r.request().url());
    if (url.origin!==origin || !files.has(url.pathname) || r.request().method()!=="GET"){
      log.blocked++;return r.abort();
    }
    return r.fulfill({body:files.get(url.pathname),
      headers:{"Content-Security-Policy":"default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src data: blob:; font-src data:; connect-src data: blob:; form-action 'none'; base-uri 'none'"},
      contentType:url.pathname.endsWith(".js")?"text/javascript; charset=utf-8":"text/html; charset=utf-8"});
  });
  const page = await context.newPage();
  page.setDefaultTimeout(12000);
  context.on("page",p=>{if (p!==page) p.close().catch(()=>{});});
  page.on("dialog", d=>d.dismiss());
  const error=e=>{if(log.errors.length<12) log.errors.push(String(e).slice(0,240))};
  page.on("pageerror",e=>error(e.message));
  page.on("console",m=>{if(m.type()==="error") error(m.text())});
  await page.goto(origin+"/index.html",{waitUntil:"load"});
  await page.evaluate(()=>document.fonts.ready.then(()=>true));
  await page.waitForTimeout(2200);
  return {page,context,log};
}

async function measure(page){
  // Isolated world: the same read-only observer for both arms, after the screenshot.
  const cdp=await page.context().newCDPSession(page);
  const tree=await cdp.send("Page.getFrameTree");
  const {executionContextId}=await cdp.send("Page.createIsolatedWorld",
    {frameId:tree.frameTree.frame.id,worldName:"read-only-measurements"});
  const check=await cdp.send("Runtime.evaluate",{
    contextId:executionContextId,returnByValue:true,
    expression:"window.MIYU_PASSIVE=true;\n"+passive+"\n;Miyu.audit()"});
  await cdp.detach();
  if(check.exceptionDetails) throw Error(check.exceptionDetails.text);
  return check.result.value;
}

async function proof(browser,files,size,out) {
  const {page,log,context}=await load(browser,files,size);
  try {
    const shot=async name=>sha(await page.screenshot({path:path.join(out,size+name+".png"),caret:"initial"}));
    const initial=await shot("");
    const surface=await measure(page);
    const details=await page.evaluate(()=>{
      const canvases=[...document.querySelectorAll("canvas")].map(c=>{
        const {x,y,width,height}=c.getBoundingClientRect();
        return {x,y,width,height};
      }).sort((a,b)=>b.width*b.height-a.width*a.height);
      return {canvases, width:innerWidth,height:innerHeight,scrollWidth:document.documentElement.scrollWidth,
        scrollHeight:document.documentElement.scrollHeight,
        three:window.THREE?.REVISION||null,
        spaces:window.Miyu?.space?.reports?.()??null,
        changes:window.Miyu?.audit?.().changes??null};
    });
    const rect=details.canvases.find(r=>r.width>90&&r.height>90);
    const item = {initial,surface,...details};
    if (rect && size==="desktop"){
      const x=rect.x+.5*rect.width,y=rect.y+.5*rect.height;
      const hit=await page.evaluate(([x,y])=>document.elementFromPoint(x,y)?.tagName,[x,y]);
      item.drag={x,y,hit};
      await page.mouse.move(x,y);
      await page.waitForTimeout(450);
      item.drag.before=sha(await page.screenshot({caret:"initial"}));
      await page.mouse.down();
      await page.mouse.move(x+rect.width*.15,y+rect.height*.04,{steps:15});
      await page.mouse.up();
      await page.waitForTimeout(900);
      item.drag.after=await shot("-drag");
    }
    return {...item,...log};
  } finally {await context.close()}
}

async function main(){
  const [site,out]=process.argv.slice(2);
  if (!site || !out) throw Error("node scripts/review_ui.cjs trusted-site new-directory");
  const source=fs.realpathSync(site);
  const destination=path.join(fs.realpathSync(path.dirname(path.resolve(out))),path.basename(path.resolve(out)));
  if (source===destination || destination.startsWith(source+path.sep)) throw Error("Output must be outside site");
  const files=readSite(site);
  fs.mkdirSync(out,{mode:0o700});
  const data={sha256:sha(files.get("/index.html")),targets:{}};
  const browser=await chromium.launch({args:["--enable-unsafe-swiftshader"]});
  try{
    data.browser=browser.version();
    for (const size of Object.keys(dimensions)) {
      try{data.targets[size]=await proof(browser,files,size,out)}
      catch(e){data.targets[size]={failed:String(e).slice(0,240)}; process.exitCode=1;}
    }
  } finally {
    await browser.close();
    fs.writeFileSync(path.join(out,"report.json"),JSON.stringify(data,null,2),{flag:"wx"});
  }
}
module.exports={load,readSite,measure};
if(require.main===module) main().catch(e=>{console.error(e);process.exitCode=1});
