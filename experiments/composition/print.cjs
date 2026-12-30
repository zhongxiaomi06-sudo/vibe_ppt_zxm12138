"use strict";
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const {pathToFileURL} = require('node:url');
const path = require('node:path');
const dir = path.resolve(process.argv[2],"delivery");
(async()=>{
const browser=await chromium.launch();
try{
const page=await browser.newPage({offline:true,viewport:{width:1800,height:1300}});
const errors=[];
page.on("pageerror",e=>errors.push(e.message));
await page.goto(pathToFileURL(path.join(dir,"Miyu-compare.html")).href);
const stats=await page.evaluate(async()=>{
 await document.fonts.ready;
 for(const image of document.querySelectorAll("figure img")){
   if(!image.complete||!image.naturalWidth)throw Error(image.alt);
 }
 return Array.from(document.querySelectorAll('section')).map(s=>{
 let f=s.lastElementChild, box=f.getBoundingClientRect();
 return [s.id, Math.round(box.top-f.previousElementSibling.getBoundingClientRect().bottom),s.scrollWidth,s.scrollHeight,s.querySelectorAll('figure img').length,...[...s.querySelectorAll("figure,.lbl,.quote")].filter(d=>d.scrollWidth>d.clientWidth+1).map(v=>v.className)];
 });
});
console.log(stats);
assert.equal(stats.length,14);
assert.equal(stats.reduce((n,r)=>n+r[4],0),60);
await page.locator("nav button").click();
assert(await page.locator("body.mask").count());
await page.locator("nav button").click();
await page.locator("figure img").first().click();
assert(await page.locator("dialog").isVisible());
await page.keyboard.press("ArrowRight");
assert((await page.locator("dialog div").textContent()).includes("2 / 60"));
await page.keyboard.press("Escape");
await page.evaluate(()=>document.activeElement.blur());
assert(!(await page.locator("dialog").isVisible()));
assert.deepEqual(errors,[]);
await page.emulateMedia({media:"print"});
await page.pdf({path:path.join(dir,"Miyu-compare.pdf"),printBackground:true,preferCSSPageSize:true});
for (const s of stats)assert(s[1]>=0 && s[2]<=1800 && s[3]<=1300 && s.length===5,s[0]+" overflow");
}finally{await browser.close()}
})();
