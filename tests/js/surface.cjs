"use strict";
const { after, before, test } = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const { chromium } = require(require.resolve("playwright", {
  paths: [process.cwd(), path.resolve(__dirname, "../../experiments/latin-ui"), path.resolve(__dirname, "../../out/v7/vendor")],
}));
const script = path.resolve(__dirname, "../../src/miyu/runtime/surface.js");
let browser;
before(async () => { browser = await chromium.launch(); });
after(async () => { await browser.close(); });

async function setup(t, html, auto = false) {
  const page = await browser.newPage({viewport: {width: 800, height: 600}});
  t.after(() => page.close());
  await page.setContent(`<!doctype html><style>body{margin:0;background:white}button{padding:0;border:0}</style>${html}`);
  await page.evaluate(passive => {
    window.MIYU_PASSIVE = passive;
    window.Miyu = { preserve: 7 };
  }, !auto);
  await page.addScriptTag({ path: script });
  return page;
}

test("passive checks report measured problems and uncertainty without collecting text", async t => {
  const page = await setup(t, `
    <div id="x" data-fit="12" style="white-space:nowrap;width:65px;overflow:hidden;color:#ccc">Confidential text</div>
    <div id="gradient" style="background:linear-gradient(white,black)">sample</div>
    <div hidden>hidden</div><div style="opacity:0"><button>hidden</button></div>
    <button id="a" style="position:absolute;left:0;width:14px;height:20px"></button>
    <button id="b" style="position:absolute;left:10px;width:35px;height:30px"></button>
  `);
  const r = await page.evaluate(() => Miyu.audit());
  assert.equal(r.version, "surface/1");
  assert.equal(r.checked.text, 2);
  assert.equal(r.checked.controls, 2);
  assert.equal(r.checked.unknownContrast, 1);
  assert.deepEqual(r.changes, []);
  assert.doesNotMatch(JSON.stringify(r), /Confidential/);
  assert.deepEqual(r.issues.map(x => x.kind).sort(), ["collision","contrast","hit","overflow"]);
});

test("only authorized repairs are applied and undone without damaging author edits", async t => {
  const page = await setup(t, `
    <div id="name" style="width:100px;white-space:nowrap;font:24px monospace" data-fit="12">ABCDEFGHI</div>
    <div id="fixed" style="width:30px;white-space:nowrap">Long long text</div>
    <button id="btn" data-hit="32" style="width:20px;height:15px"></button>
  `);
  const result = await page.evaluate(() => {
    const n = document.getElementById("name");
    const start = Miyu.repair();
    const size = parseFloat(getComputedStyle(n).fontSize);
    const repeat = Miyu.repair();
    document.querySelector("#btn").style.minHeight = "44px";
    return {start, repeat, size, undo:Miyu.undo(), h:btn.style.minHeight, w:btn.style.minWidth, font:n.style.fontSize};
  });
  assert.equal(result.start.changes.length, 3);
  assert.deepEqual(result.start.issues.map(i => i.target), ["#fixed"]);
  assert.deepEqual(result.start, result.repeat);
  assert.ok(result.size >= 12 && result.size < 24);
  assert.equal(result.font, "24px");
  assert.equal(result.h, "44px");
  assert.equal(result.w, "");
  assert.deepEqual(result.undo.changes, []);
});

test("unsatisfiable minimum sizes and improvements causing new collisions roll back", async t => {
  const page = await setup(t, `
    <div data-fit="16" style="width:15px;white-space:nowrap;font-size:21px">ABCDEFGHI</div>
    <button data-hit="44" style="position:absolute;left:5px;width:20px;height:20px"></button>
    <button style="position:absolute;left:30px;width:30px;height:40px"></button>
  `);
  const r = await page.evaluate(() => {
    const before = Miyu.audit();
    const after = Miyu.repair();
    return {before,after};
  });
  assert.deepEqual(r.before, r.after);
  assert.deepEqual(r.after.issues.map(i=>i.kind).sort(), ["hit","overflow"]);
});

test("automatic changes reset at a larger responsive breakpoint and pause after undo", async t => {
  const page = await setup(t, `
    <div data-fit="12" style="white-space:nowrap;width:12vw;font:24px monospace">ABCDEFGHI</div>
  `, true);
  await page.waitForFunction(() => Miyu.audit().changes.length === 1, null, {timeout:2000});
  await page.setViewportSize({width:1500,height:600});
  await page.waitForFunction(() => Miyu.audit().changes.length === 0, null, {timeout:2000});
  await page.evaluate(() => Miyu.undo());
  await page.setViewportSize({width:800,height:600});
  await page.evaluate(() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(() => r()))));
  assert.equal(await page.evaluate(() => Miyu.audit().changes.length), 0);
});

test("texture returns a real 2D canvas, checks limits and preserves siblings", async t => {
  const page = await setup(t,"");
  const r = await page.evaluate(() => {
    const c = Miyu.texture(10,20,(ctx,w,h)=>ctx.fillRect(0,0,w,h));
    const errors = [];
    for (const args of [[0,1],[12,0.7],[8193,2],[8192,8192]]) {
      try { Miyu.texture(...args,()=>{}); } catch (e) { errors.push(e.name); }
    }
    return [Miyu.preserve, c.width,c.height,c.toDataURL().startsWith("data:image/png"),
      c.getContext("2d").getImageData(9,19,1,1).data[3], errors];
  });
  assert.deepEqual(r, [7,10,20,true,255,Array(4).fill("RangeError")]);
});
