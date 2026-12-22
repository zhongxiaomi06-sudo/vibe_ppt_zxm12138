"use strict";

// Read actual font use from sealed Miyu HTML. No credentials, browser profile or file:// pages.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const {createHash} = require("node:crypto");
const repo = path.resolve(__dirname, "../..");
const {chromium} = require(require.resolve("playwright", {
  paths: [path.join(repo, "experiments/latin-ui"), path.join(repo, "out/v7/vendor")],
}));
const root = path.join(repo, "out/v10");
assert.equal(path.resolve(process.argv[2] || "."), root, "Expected out/v10");
const roles = ["title", "subtitle", "meta", "source"];
const policy = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:; base-uri 'none'; form-action 'none'; frame-src 'none'; object-src 'none'; script-src 'none'";
const url = "https://miyu.invalid/";

function read(file) {
  assert.equal(fs.realpathSync(file), file, "Unexpected path or symbolic link");
  assert(fs.statSync(file).size <= 8 * 1024 * 1024, "Oversized proof");
  return fs.readFileSync(file, "utf8");
}
const json = file => JSON.parse(read(file));

function proof(base, id, arm, index) {
  const folder = path.join(base, "checked", id, arm);
  const receipt = path.join(folder, "receipt.json");
  const slot = path.join(folder, String(index));
  if (!fs.existsSync(receipt) || !fs.existsSync(path.join(slot, "source.html"))) return;
  const {input_dir: input} = json(receipt);
  assert(["engine", "browser", "recovery", "host-engine"].some(prefix =>
    input === [prefix, id, arm].join("/")), "Unexpected producer");
  const origin = path.join(base, input);
  const run = json(path.join(origin, "run.json"));
  assert(run.ok && run.sealed && run.arm === arm, "Unsealed submission");
  const final = JSON.parse(read(path.join(origin, "calls.jsonl")).trim().split("\n").at(-1));
  const report = json(path.join(slot, "report.json"));
  assert(final.action === "finish" && report.schema === "miyu.quality/1");
  const html = read(path.join(slot, "source.html"));
  const digest = createHash("sha256").update(html).digest("hex");
  assert.equal(digest, report.source_sha256);
  assert.equal(digest, final.sha256[index - 1]);
  assert(!/<(?:script|iframe|frame|object|embed|base|link|form|foreignObject|animate\w*|set)\b|<meta\b[^>]*http-equiv|\son\w+\s*=/i.test(html), "Active content");
  return html;
}

async function inspect(page, cdp) {
  await page.goto(url);
  await page.evaluate(() => document.fonts.ready);
  const {root: doc} = await cdp.send("DOM.getDocument");
  const result = {};
  for (const role of roles) {
    const selector = 'main > div[data-role="' + role + '"]';
    const {nodeId} = await cdp.send("DOM.querySelector", {nodeId: doc.nodeId, selector});
    const fonts = nodeId ? (await cdp.send("CSS.getPlatformFontsForNode", {nodeId})).fonts : [];
    result[role] = fonts.map(({familyName, glyphCount, isCustomFont}) =>
      ({familyName, glyphCount, isCustomFont}));
  }
  assert(result.title.some(x => x.glyphCount > 0), "No visible title glyphs");
  return result;
}

async function main() {
  const result = {};
  const skipped = [];
  const browser = await chromium.launch();
  try {
    const ctx = await browser.newContext({offline: true, javaScriptEnabled: false, locale: "zh-CN",
      timezoneId: "UTC", serviceWorkers: "block", acceptDownloads: false, reducedMotion: "reduce"});
    let html;
    await ctx.route("**/*", route => {
      const req = route.request();
      if (req.url() !== url || !req.isNavigationRequest()) return route.abort();
      return route.fulfill({body: html, contentType: "text/html; charset=utf-8",
        headers: {"Content-Security-Policy": policy, "Cache-Control": "no-store"}});
    });
    const page = await ctx.newPage();
    page.setDefaultTimeout(9000);
    const cdp = await ctx.newCDPSession(page);
    await cdp.send("DOM.enable");
    await cdp.send("CSS.enable");
    for (const {id, width, height} of json(path.join(root, "tasks.json"))) {
      assert(/^[a-z]+$/.test(id) && !Object.hasOwn(result, id));
      assert([width, height].every(x => Number.isInteger(x) && x > 0 && x <= 8192));
      result[id] = {};
      await page.setViewportSize({width, height});
      for (const [prefix, base] of [["", root], ["old", path.join(repo, "out/v9")]]) {
        for (const arm of ["B", "D"]) for (let index = 1; index <= 3; index++) {
          const code = prefix + arm + index;
          html = proof(base, id, arm, index);
          if (html) result[id][code] = await inspect(page, cdp);
          else skipped.push(id + "/" + code);
        }
      }
    }
  } finally {
    await browser.close();
  }
  const file = path.join(root, "platform-fonts.json");
  const temp = file + "." + process.pid;
  fs.writeFileSync(temp, JSON.stringify(result, null, 2) + "\n", {flag: "wx"});
  fs.renameSync(temp, file);
  console.log(JSON.stringify({measured: Object.keys(result).length * 12 - skipped.length, skipped}));
}

main().catch(error => { console.error(error); process.exitCode = 1; });
