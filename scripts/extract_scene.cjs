#!/usr/bin/env node
"use strict";

// Read-only snapshot. No dev server, writes inside the input tree, or access to
// arbitrary site files. JavaScript executes only in a fresh Chromium context.
const fs = require("node:fs");
const path = require("node:path");
const {createHash} = require("node:crypto");

const root = path.resolve(__dirname, "..");
const paths = [process.cwd(), ...["experiments/latin-ui", "out/v7/vendor"].map(p => path.join(root,p))];
const {chromium} = require(require.resolve("playwright",{paths}));
const three = require.resolve("three",{paths});
const library = path.resolve(path.dirname(three),"..");
const digest = b => createHash("sha256").update(b).digest("hex");
const origin = "https://offline.invalid";
const output = (p, data) => fs.writeFileSync(p, data, {flag:"wx"});
const json = obj => JSON.stringify(obj,null,2) + "\n";

async function isolated(browser, files, task) {
  const context = await browser.newContext({
    serviceWorkers:"block", acceptDownloads:false, offline:true,
    viewport:{width:1440,height:900}, deviceScaleFactor:1
  });
  const telemetry = {blocked:0,errors:0};
  try {
    await context.routeWebSocket("**/*", socket => {
      telemetry.blocked++;
      socket.close();
    });
    await context.route("**/*", async route => {
      const req = route.request();
      const url = new URL(req.url());
      const file = url.origin === origin && req.method() === "GET" && files.get(url.pathname);
      if (!file) {
        telemetry.blocked++;
        await route.abort();
        return;
      }
      const html = url.pathname.endsWith(".html");
      await route.fulfill({
        status:200,
        contentType:html ? "text/html; charset=utf-8" : "text/javascript; charset=utf-8",
        headers:{"Content-Security-Policy": [
          "default-src 'none'", "script-src 'self' 'unsafe-inline'", "style-src 'unsafe-inline'",
          "img-src data: blob:", "font-src data:", "connect-src data: blob:",
          "object-src 'none'", "form-action 'none'", "base-uri 'none'"
        ].join("; ")},
        body:file
      });
    });
    const page = await context.newPage();
    context.on("page", p => { if (p !== page) p.close().catch(()=>{}); });
    page.on("pageerror", () => telemetry.errors++);
    page.on("dialog", d => d.dismiss());
    await page.goto(origin+"/index.html",{timeout:15000});
    return await task(page,telemetry);
  } finally {
    await context.close();
  }
}

// Called in the site context by CDP on an array of live THREE.Scene objects.
// Clone prior to serialization. In particular, parametric geometries can have
// authored vertex edits not represented by their constructor dimensions.
function snapshot() {
  const results = [];
  for (const original of this) {
    if (!original.isScene || !Array.isArray(original.children)) continue;
    const stats = {meshes:0, visibleMeshes:0, instances:0, lines:0, points:0, sprites:0};
    const materials = new Set(), maps = new Set(), images = new Map();
    const geometry = new Map();
    const clone = original.clone(true);
    function visit(obj, parentVisible) {
      const visible = parentVisible && obj.visible;
      if (obj.isMesh || obj.isLine || obj.isPoints || obj.isSprite) {
        const all = [obj.material].flat().filter(Boolean);
        const enabled = visible && all.some(m => m.visible);
        if (obj.isMesh) {
          stats.meshes++;
          stats.instances += obj.isInstancedMesh ? obj.count : 1;
          if (enabled) stats.visibleMeshes++;
        }
        if (obj.isLine) stats.lines++;
        if (obj.isPoints) stats.points++;
        if (obj.isSprite) stats.sprites++;
        if (obj.geometry?.isBufferGeometry && !obj.isSprite) {
          const g = obj.geometry;
          if (!geometry.has(g)) geometry.set(g,new THREE.BufferGeometry().copy(g));
          obj.geometry = geometry.get(g);
        }
        for (const m of all) {
          materials.add(m);
          for (const [slot,tex] of Object.entries(m)) {
            if (!tex?.isTexture) continue;
            maps.add(tex);
            const image = tex.image;
            if (!(image instanceof HTMLCanvasElement)) continue;
            if (!images.has(image)) images.set(image,{
              width:image.width,height:image.height,visible:false,
              image:imageData(image),maps:new Set(),slots:new Set()
            });
            const meta = images.get(image);
            meta.maps.add(tex.uuid);
            meta.slots.add(slot);
            meta.visible ||= enabled && m.visible;
          }
        }
      }
      for (const child of obj.children) visit(child,visible);
    }
    function imageData(c) { return c.toDataURL("image/png"); }
    visit(clone,true);
    if (!(stats.meshes || stats.lines || stats.points || stats.sprites)) continue;
    stats.materials = materials.size;
    stats.textures = maps.size;
    stats.geometries = geometry.size;
    stats.canvases = images.size;
    const textures = Array.from(images.values(),m=>({
      ...m,maps:[...m.maps],slots:[...m.slots]
    }));
    results.push({stats,textures,native:clone.toJSON()});
  }
  results.sort((a,b)=>b.stats.visibleMeshes-a.stats.visibleMeshes || b.stats.meshes-a.stats.meshes);
  return JSON.stringify(results);
}

async function capture(page,telemetry) {
  await page.evaluate(async () => {
    await document.fonts.ready;
    await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
    if (window.THREE?.REVISION !== "160") throw new Error("THREE r160 must be global");
  });
  const cdp = await page.context().newCDPSession(page);
  const group = "snapshot";
  try {
    const {result} = await cdp.send("Runtime.evaluate",{
      expression:"window.THREE.Scene.prototype",objectGroup:group
    });
    const {objects} = await cdp.send("Runtime.queryObjects",{
      prototypeObjectId:result.objectId,objectGroup:group
    });
    const res = await cdp.send("Runtime.callFunctionOn",{
      objectId:objects.objectId,functionDeclaration:snapshot.toString(),
      returnByValue:true,objectGroup:group
    });
    if (res.exceptionDetails) throw new Error("Scene snapshot failed: "+res.exceptionDetails.text);
    const scenes = JSON.parse(res.result.value);
    if (!scenes.length) throw new Error("No retained THREE.Scene with geometry");
    return {scenes,telemetry};
  } finally {
    await cdp.send("Runtime.releaseObjectGroup",{objectGroup:group});
    await cdp.detach();
  }
}

function modules() {
  const files = new Map([["/index.html",Buffer.from(
    '<!doctype html><script type="importmap">{"imports":{"three":"/build/three.module.js"}}</script>'
  )]]);
  for (const file of [
    "build/three.module.js", "examples/jsm/exporters/GLTFExporter.js",
    "examples/jsm/loaders/GLTFLoader.js", "examples/jsm/utils/TextureUtils.js",
    "examples/jsm/utils/BufferGeometryUtils.js"
  ]) files.set("/"+file,fs.readFileSync(path.join(library,file)));
  return files;
}

async function convert(native) {
  const THREE = await import("three");
  const {GLTFExporter} = await import("/examples/jsm/exporters/GLTFExporter.js");
  const scene = await new THREE.ObjectLoader().parseAsync(native);
  const limitations = new Set();
  scene.traverse(obj=>{
    const mats = [obj.material].flat().filter(Boolean);
    if (obj.isSprite) limitations.add("sprite");
    if (mats.length && mats.every(m=>!m.visible || m.isShadowMaterial)) {
      obj.visible = false;
      limitations.add("hidden-or-shadow-only");
    }
    for (const m of mats) {
      if (!m.isMeshStandardMaterial && !m.isMeshBasicMaterial) limitations.add(m.type);
    }
  });
  const bytes = await new GLTFExporter().parseAsync(scene,{binary:true,onlyVisible:true});
  const uri = await new Promise((resolve,reject)=>{
    const r = new FileReader();
    r.onerror = () => reject(r.error);
    r.onload = () => resolve(r.result);
    r.readAsDataURL(new Blob([bytes]));
  });
  return {data:uri.split(",")[1],limitations:[...limitations]};
}

// Verify the actual bytes persisted on disk through an independent loader.
async function verify(encoded) {
  const {GLTFLoader} = await import("/examples/jsm/loaders/GLTFLoader.js");
  const bytes = Uint8Array.from(atob(encoded),c=>c.charCodeAt(0));
  const gltf = await new GLTFLoader().parseAsync(bytes.buffer,"");
  const json = gltf.parser.json;
  let meshes = 0, lines = 0, points = 0;
  gltf.scene.traverse(o=>{
    if (o.isMesh) meshes++;
    if (o.isLine) lines++;
    if (o.isPoints) points++;
  });
  if (!meshes && !lines && !points) throw new Error("GLB contained no visible geometry");
  return {readable:true,meshes,lines,points,materials:json.materials?.length||0,
    textures:json.textures?.length||0,images:json.images?.length||0};
}

function png(uri) {
  if (!uri.startsWith("data:image/png;base64,")) throw new Error("Expected Canvas PNG");
  const b = Buffer.from(uri.slice(22),"base64");
  if (b.subarray(0,8).toString("hex")!=="89504e470d0a1a0a") throw new Error("Bad PNG");
  return b;
}

async function extract(site, dest) {
  if (!site || !dest) throw new Error("Usage: node scripts/extract_scene.cjs SITE_FOLDER FRESH_OUTPUT_FOLDER");
  if (require(three).REVISION!=="160") throw new Error("Expected three@0.160.x");
  const input = fs.realpathSync(site);
  const dir = path.join(fs.realpathSync(path.dirname(path.resolve(dest))),path.basename(path.resolve(dest)));
  if (dir===input || dir.startsWith(input+path.sep)) throw new Error("Output must be outside site");
  if (fs.existsSync(dir)) throw new Error("Output must not exist");
  const files = new Map();
  const report = {revision:160,viewport:[1440,900],source:{},scenes:[]};
  for (const name of ["index.html","three.min.js","miyu.js"]) {
    const file = path.join(input,name);
    if (!fs.existsSync(file) && name==="miyu.js") continue;
    if (!fs.lstatSync(file).isFile()) throw new Error("Expected regular file: "+name);
    const b = fs.readFileSync(file);
    report.source[name] = digest(b);
    files.set("/"+name,b);
  }
  const browser = await chromium.launch({args:["--enable-unsafe-swiftshader"]});
  let failed = false;
  try {
    const {scenes,telemetry} = await isolated(browser,files,capture);
    fs.mkdirSync(dir);
    report.sourceLoad = telemetry;
    await isolated(browser,modules(),async(page,info)=>{
      const warnings = new Set();
      page.on("console",m=>{
        if (m.type()==="warning" && m.text().startsWith("THREE.")) warnings.add(m.text().slice(0,180));
      });
      for (const [index,{native,textures,stats}] of scenes.entries()) {
        const id = index===0?"scene":"scene-"+(index+1);
        const file = id+".json";
        const glb = id+".glb";
        const entry = {file,stats,textures:[]};
        report.scenes.push(entry);
        output(path.join(dir,file),JSON.stringify(native));
        const sub = id+"-textures";
        if (textures.length) fs.mkdirSync(path.join(dir,sub));
        for (const [n,{image,...meta}] of textures.entries()) {
          const pngFile = sub+"/"+String(n+1).padStart(3,"0")+".png";
          const bytes = png(image);
          output(path.join(dir,pngFile),bytes);
          entry.textures.push({...meta,file:pngFile,sha256:digest(bytes)});
        }
        warnings.clear();
        try {
          const {data,limitations} = await page.evaluate(convert,native);
          const target = path.join(dir,glb);
          output(target,Buffer.from(data,"base64"));
          const bytes = fs.readFileSync(target);
          const checked = await page.evaluate(verify,bytes.toString("base64"));
          entry.glb = {file:glb,sha256:digest(bytes),bytes:bytes.length,...checked,limitations};
        } catch(e) {
          failed = true;
          entry.glb = {readable:false,error:e.message.split("\n")[0].slice(0,240)};
        }
        entry.warnings = [...warnings];
      }
      report.converterLoad = info;
    });
    output(path.join(dir,"report.json"),json(report));
    if (failed) throw new Error("GLB conversion or verification failed. See report.json");
    return report;
  } finally {
    await browser.close();
  }
}

module.exports = {extract};
if (require.main===module) extract(...process.argv.slice(2)).then(report=>{
  console.log(json(report.scenes.map(({file,stats,glb})=>({file,...stats,glb}))));
}).catch(err=>{
  console.error(err.message);
  process.exitCode = 1;
});
