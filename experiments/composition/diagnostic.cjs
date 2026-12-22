"use strict";
const {chromium}=require("playwright");
const {pathToFileURL}=require("node:url");
const path=require("node:path");
const dir=path.resolve(process.argv[2]);
(async()=>{
const b=await chromium.launch();
try {
const p=await b.newPage({offline:true,viewport:{width:1800,height:1300}});
await p.goto(pathToFileURL(path.join(dir,'diagnostic.html')).href);
const ok=await p.evaluate(()=>Array.from(document.querySelectorAll("section")).map(s=>s.lastElementChild.getBoundingClientRect().top-s.lastElementChild.previousElementSibling.getBoundingClientRect().bottom));
if(ok.some(v=>v<0)||!ok.length)throw Error('bad height '+ok);
console.log(ok);
await p.pdf({path:path.join(dir,"delivery","Miyu-followup.pdf"),preferCSSPageSize:true,printBackground:true});
}finally{await b.close()}
})();
