"use strict";
const path = require("node:path");
const assert = require("node:assert/strict");
const {pathToFileURL} = require("node:url");
const fs = require("node:fs");
const {chromium} = require(require.resolve("playwright", {
  paths:[process.cwd(),path.join(__dirname,"../latin-ui"),path.join(__dirname,"../../out/v7/vendor")]
}));

async function printBook(root,destination) {
  assert(!fs.existsSync(destination));
  const browser=await chromium.launch({headless:true});
  try {
    const page=await browser.newPage({viewport:{width:1500,height:950}});
    await page.route(/^https?:/,route=>route.abort());
    await page.goto(pathToFileURL(path.join(root,"index.html")).href);
    const failed=await page.evaluate(()=>[...document.images]
      .filter(i=>!i.complete||i.naturalWidth<1||i.naturalHeight<1).map(i=>i.alt));
    assert.deepEqual(failed,[]);
    assert.equal(await page.locator("article").count(),12);
    assert.equal(await page.locator("img").count(),96);
    for (const width of [1500,390]){
      await page.setViewportSize({width,height:950});
      const errors=await page.evaluate(()=>[
        document.documentElement.scrollWidth>innerWidth+1,
        ...[...document.querySelectorAll("figure")].map(n=>n.scrollWidth>n.clientWidth+1)
      ].filter(Boolean).length);
      console.log({width,errors});
      assert.equal(errors,0);
    }
    await page.setViewportSize({width:1500,height:1050});
    await page.emulateMedia({media:"print"});
    await page.evaluate(()=>{
      // Local, single-use file links are meaningful only in the offline HTML.
      for (const a of document.links) {
        if(a.protocol==="file:")a.dataset.strip="yes";
      }
      for(const a of document.querySelectorAll("a[data-strip]")){
        if(a.querySelector("img"))a.replaceWith(a.querySelector("img"));
        else if(a.textContent==="自动修正前")a.replaceWith("含自动修正");
        else a.remove();
      }
    });
    const pdf=await page.pdf({preferCSSPageSize:true,printBackground:true,tagged:true});
    fs.mkdirSync(path.dirname(destination),{recursive:true});
    fs.writeFileSync(destination,pdf,{flag:"wx"});
  } finally {await browser.close()}
}
printBook(path.resolve(process.argv[2]),path.resolve(process.argv[3])).catch(e=>{console.error(e);process.exitCode=1;});
