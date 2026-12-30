"use strict";
const {test} = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const {execFileSync} = require("node:child_process");

test("passive checks never apply fixes to the original",t=>{
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),"miyu-review-"));
  t.after(()=>fs.rmSync(dir,{recursive:true,force:true}));
  const site=path.join(dir,"site");
  fs.mkdirSync(site);
  const input=path.join(site,"index.html");
  const html='<!doctype html><meta name="viewport" content="width=device-width"><body style="background:white"><button style="width:15px;height:12px" data-hit="40">x</button></body>';
  fs.writeFileSync(input,html);
  const out=path.join(dir,"proof");
  execFileSync(process.execPath,[path.join(__dirname,"../../scripts/review_ui.cjs"),site,out]);
  assert.equal(fs.readFileSync(input,"utf8"),html);
  const data=JSON.parse(fs.readFileSync(path.join(out,"report.json")));
  for(const size of ["desktop","mobile"]){
    const result=data.targets[size];
    assert.equal(result.changes,null);
    assert.equal(result.surface.issues.some(i=>i.kind==="hit"),true);
    assert.equal(result.errors.length,0);
    assert.equal(result.surface.viewport.width,size==="desktop"?1440:390);
    assert.equal(fs.statSync(path.join(out,size+".png")).size>100,true);
  }
});
