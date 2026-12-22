"use strict";
const { after, before, test } = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const opts = {paths: [process.cwd(), path.resolve(__dirname, "../../experiments/latin-ui"), path.resolve(__dirname, "../../out/v7/vendor")]};
const { chromium } = require(require.resolve("playwright", opts));
const three = path.resolve(path.dirname(require.resolve("three", opts)), "three.min.js");
const script = path.resolve(__dirname, "../../src/miyu/runtime/space.js");
let browser;
before(async () => { browser = await chromium.launch({args:["--enable-unsafe-swiftshader"]}); });
after(async () => { await browser.close(); });

async function setup(t) {
  const page = await browser.newPage({viewport:{width:640, height:480}});
  const errors = [];
  page.on("pageerror", e => errors.push(e.message));
  t.after(async () => { await page.close(); assert.deepEqual(errors, []); });
  await page.setContent('<!doctype html><style>body{margin:0}#v{width:100vw;height:100vh}</style><div id="v"></div>');
  await page.addScriptTag({path:three});
  await page.evaluate(() => { window.Miyu = {existing:1}; });
  await page.addScriptTag({path:script});
  return page;
}

test("texture PNG, material sharing, fit and disposal", async t => {
  const page = await setup(t);
  const r = await page.evaluate(() => {
    const s = Miyu.space({mount:"#v"});
    const tx = s.texture(64,128,(c,w,h) => c.fillRect(0,0,w,h));
    const a = s.mat({map:tx});
    const g = s.group(4,8,1);
    g.rotation.y = .7;
    const u = s.box(1,1,1,a,0,0,0,g);
    const v = s.box(1,1,1,a,1,0,0,g);
    s.contact();
    s.fit(g);
    const out = {before:Miyu.space.reports(),shared:u.material===v.material && u.geometry===v.geometry,
      png:s.png(tx).slice(0,22),calls:s.renderer.info.render.calls,preserved:Miyu.existing};
    s.dispose();
    return {...out,after:Miyu.space.reports(),canvas:!!document.querySelector("canvas")};
  });
  assert.equal(r.before.length,1);
  const [a] = r.before;
  assert.ok(a.ok && r.shared && !r.canvas && r.calls > 0);
  assert.equal(r.preserved,1);
  assert.equal(a.triangles,24);
  assert.equal(a.textures,1);
  assert.equal(a.materials,1);
  assert.equal(a.meshes,2);
  assert.equal(r.png,"data:image/png;base64,");
  assert.deepEqual(r.after,[]);
});

test("adaptive fit through resize, orbit, zoom and reset", async t => {
  const p = await setup(t);
  const home = await p.evaluate(() => {
    const s = window.s = Miyu.space({mount:"#v",shadows:false});
    const g = s.group(-14,20,4);
    g.rotation.z = .32;
    s.ball(1,0,0,0,0,g);
    s.cyl(0,.1,5,0,8,2,-1,g);
    s.ball(1000,0,5000,0,0).visible = false;
    s.fit(g);
    return s.camera.position.toArray();
  });
  for (const width of [640,170,980,640]) {
    await p.setViewportSize({width,height:480});
    await p.waitForFunction(w => s.report().width===w,width);
    const r = await p.evaluate(() => s.report());
    assert.ok(r.ok);
    assert.ok(Math.max(...r.coverage) <= 1/1.12 + .0001);
    assert.equal(r.meshes,2);
  }
  await p.mouse.move(60,180);
  await p.mouse.down();
  await p.mouse.move(370,100);
  await p.mouse.up();
  assert.notDeepEqual(await p.evaluate(()=>s.camera.position.toArray()),home);
  assert.ok(await p.evaluate(()=>s.report().ok));
  await p.mouse.wheel(0,-450);
  await p.waitForFunction(()=>s.report().zoom>1);
  assert.ok(await p.evaluate(()=>s.report().clipped>0));
  await p.mouse.dblclick(210,200);
  assert.deepEqual(await p.evaluate(()=>s.camera.position.toArray()),home);
  assert.ok(await p.evaluate(()=>s.report().ok));
});

test("invalid sizes, direct geometry and manual light control", async t => {
  const p = await setup(t);
  const r = await p.evaluate(() => {
    const s = Miyu.space({lights:false,eye:[0,1,0]});
    for (const fn of [()=>s.box(0,1,2),()=>s.cyl(0,0,1),()=>s.ball(NaN),
      ()=>s.fit(),()=>s.texture(10.1,4,()=>{}),()=>s.group(0,Infinity)]) {
      let caught = false;
      try { fn(); } catch (e) { caught = e instanceof RangeError; }
      if (!caught) throw new Error("unvalidated input");
    }
    const m = new THREE.Mesh(new THREE.BoxGeometry(.001,1,.1),new THREE.MeshBasicMaterial());
    s.scene.add(m);
    s.fit();
    m.position.x=4;
    const clipped = s.report().clipped;
    s.reset();
    return {ok:s.report().ok,clipped,lights:s.scene.children.filter(o=>o.isLight).length};
  });
  assert.deepEqual(r,{ok:true,clipped:1,lights:0});
});

test("native pinch and keyboard reset, reports track visible instances only", async t => {
  const p = await setup(t);
  await p.evaluate(() => {
    const s = window.s = Miyu.space({mount:"#v",shadows:false});
    const g = new THREE.InstancedMesh(new THREE.BoxGeometry(),new THREE.MeshNormalMaterial(),2);
    g.setMatrixAt(0,new THREE.Matrix4().makeTranslation(-3,0,0));
    g.setMatrixAt(1,new THREE.Matrix4().makeTranslation(3,0,0));
    s.scene.add(g);
    s.box(10,10,10,0,20,10,1).visible=false;
    s.fit();
  });
  const r = await p.evaluate(() => s.report());
  assert.deepEqual(r.bounds,[7,1,1]);
  assert.equal(r.triangles,24);
  assert.equal(r.clipped,0);
  const session = await p.context().newCDPSession(p);
  const touch = (type, xs) => session.send("Input.dispatchTouchEvent",{
    type,touchPoints:xs.map((x,id)=>({x,y:170,id}))
  });
  await touch("touchStart",[180,300]);
  await touch("touchMove",[140,360]);
  await touch("touchEnd",[]);
  await p.waitForFunction(()=>s.report().zoom>1,null,{timeout:2000});
  await p.locator("canvas").press("Home");
  assert.deepEqual(await p.evaluate(()=>s.report()),r);
});
