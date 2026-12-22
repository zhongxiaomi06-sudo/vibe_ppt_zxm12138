"use strict";
const {test} = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const fs = require("node:fs");
const os = require("node:os");
const {extract} = require("../../scripts/extract_scene.cjs");
const paths = ["experiments/latin-ui","out/v7/vendor"].map(p=>path.resolve(__dirname,"../..",p));
const three = path.join(path.dirname(require.resolve("three",{paths})),"three.min.js");

function prepare(t) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(),"miyu-extract-"));
  t.after(()=>fs.rmSync(dir,{recursive:true,force:true}));
  const site = path.join(dir,"site"), dest = path.join(dir,"snapshot");
  fs.mkdirSync(site);
  fs.copyFileSync(three,path.join(site,"three.min.js"));
  return {site,dest};
}

test("isolated snapshot keeps edited buffers, material and Canvas links without modifying site",async t=>{
  const {site,dest} = prepare(t);
  const source = `<!doctype html>
    <script src="three.min.js"></script>
    <script src="not-allowed.js"></script>
    <script src="https://outside.invalid/a.js"></script>
    <script>
    (() => {
      const scene = new THREE.Scene();
      const ctx = document.createElement("canvas").getContext("2d");
      ctx.canvas.width=32;
      ctx.canvas.height=24;
      ctx.fillRect(3,1,10,9);
      const tx = new THREE.CanvasTexture(ctx.canvas);
      const m = new THREE.MeshStandardMaterial({map:tx});
      const g = new THREE.BoxGeometry(1,2,3);
      g.attributes.position.setY(0,123);
      const one = new THREE.Mesh(g,m);
      scene.add(one);
      const hidden = new THREE.Group();
      hidden.visible = false;
      hidden.add(one.clone());
      scene.add(hidden);
      const two = new THREE.Mesh(g,new THREE.MeshStandardMaterial({map:tx.clone()}));
      scene.add(two);
      const retain = new THREE.Scene();
      retain.add(new THREE.Mesh(new THREE.SphereGeometry(), new THREE.MeshBasicMaterial()));
      window.addEventListener("click",()=>console.log(scene.children,retain.children));
    })()
    </script>`;
  fs.writeFileSync(path.join(site,"index.html"),source);
  fs.writeFileSync(path.join(site,"not-allowed.js"),"throw new Error('not allowed')");
  const r = await extract(site,dest);
  assert.equal(r.sourceLoad.errors,0);
  assert.ok(r.sourceLoad.blocked>=1);
  assert.equal(r.converterLoad.errors,0);
  assert.equal(r.scenes.length,2);
  const primary = r.scenes[0];
  assert.deepEqual(primary.stats,{
    meshes:3,visibleMeshes:2,instances:3,lines:0,points:0,sprites:0,
    materials:2,textures:2,geometries:1,canvases:1
  });
  assert.equal(primary.textures[0].maps.length,2);
  const bytes = fs.readFileSync(path.join(dest,primary.textures[0].file));
  assert.equal(bytes.readUInt32BE(16),32);
  assert.equal(bytes.readUInt32BE(20),24);
  assert.equal(primary.glb.meshes,2);
  assert.equal(primary.glb.materials,2);
  assert.ok(primary.glb.images>0);
  for (const {glb} of r.scenes) {
    assert.ok(glb.readable);
    assert.equal(fs.readFileSync(path.join(dest,glb.file)).subarray(0,4).toString(),"glTF");
  }
  const data = JSON.parse(fs.readFileSync(path.join(dest,primary.file),"utf8"));
  assert.equal(data.geometries[0].data.attributes.position.array[1],123);
  assert.equal(data.object.children[1].visible,false);
  assert.equal(fs.readFileSync(path.join(site,"index.html"),"utf8"),source);
  assert.deepEqual(fs.readdirSync(site).sort(),["index.html","not-allowed.js","three.min.js"]);
  await assert.rejects(extract(site,dest),/must not exist/);
});

test("output cannot overlap site and symlinked scripts are rejected",async t=>{
  const {site,dest} = prepare(t);
  fs.symlinkSync("three.min.js",path.join(site,"index.html"));
  await assert.rejects(extract(site,path.join(site,"out")),/outside site/);
  await assert.rejects(extract(site,dest),/regular file/);
  assert.ok(!fs.existsSync(dest));
});

test("anonymous active scene with contact shadow is reloadable and no texture is fabricated",async t=>{
  const {site,dest} = prepare(t);
  fs.copyFileSync(path.resolve(__dirname,"../../src/miyu/runtime/space.js"),path.join(site,"miyu.js"));
  fs.writeFileSync(path.join(site,"index.html"),`<!doctype html>
    <body><script src="./three.min.js"></script>
    <script src="./miyu.js"></script>
    <script>
    (() => {
      const s = Miyu.space();
      s.cyl(.4,.7,2,0x808080);
      s.contact();
      s.fit();
    })();
    </script>`);
  const r=await extract(site,dest);
  const {stats,glb} = r.scenes[0];
  assert.equal(r.sourceLoad.errors,0);
  assert.equal(stats.meshes,2);
  assert.equal(stats.canvases,0);
  assert.equal(stats.textures,0);
  assert.ok(glb.readable);
  assert.equal(glb.meshes,1);
  assert.ok(glb.limitations.includes("ShadowMaterial"));
  assert.ok(!fs.existsSync(path.join(dest,"scene-textures")));
});
