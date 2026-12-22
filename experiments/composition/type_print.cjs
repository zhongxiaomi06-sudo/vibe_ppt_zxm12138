"use strict";

// Render only the generated offline review book. Validate its PDF and CSV before replacing the PDF.
const assert = require("node:assert/strict");
const { spawnSync } = require("node:child_process");
const fs = require("node:fs");
const { createHash } = require("node:crypto");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const repo = path.resolve(__dirname, "../..");
const { chromium } = require(require.resolve("playwright", {
  paths: [process.cwd(), path.join(repo, "experiments/latin-ui"), path.join(repo, "out/v7/vendor")],
}));
const root = path.resolve(process.argv[2]);
const file = ext => path.join(root, "delivery", "Miyu-type" + ext);
const rows = JSON.parse(fs.readFileSync(path.join(root, "reviewed.json"), "utf8"));
const expectedImages = rows.filter(r => r.path).length;
const pending = file("." + process.pid + ".pdf");

// Keep CSV and PDF checks in the project's existing Python environment.
function verifyExport() {
  const check = spawnSync(path.join(repo, ".venv/bin/python"), ["-c", String.raw`
import csv, hashlib, json, sys
from pathlib import Path
from pypdf import PdfReader

pdf = Path(sys.argv[1])
root = pdf.parents[1]
def read(name):
    with (root/"delivery"/name).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))

ratings = json.loads((root/"reviewed.json").read_bytes())
ledger = read("Miyu-type.csv")
groups = read("Miyu-type-summary.csv")
key = lambda r: (r["task"], r["code"])
index = {key(r):r for r in ledger}
assert len(index) == len(ledger) == len(ratings) == 84
assert len(groups) == 36
for r in ratings:
    line = index[key(r)]
    for k in ["score", "type", "ok", "path"]:
        assert line[k] == (str(r[k]) if r[k] is not None else ""), (key(r),k)
    digest = hashlib.sha256((root/r["path"]).read_bytes()).hexdigest() if r["path"] else ""
    assert digest == line["sha256"], key(r)
for summary in groups:
    subset = [r for r in ledger if all(r[k] == summary[k] for k in ("model","task","version"))]
    assert len(subset) == int(summary["total"]) > 0
    assert int(summary["passed"]) == sum(r["ok"] == "True" for r in subset)
    for field in ("score","type"):
        values = [int(r[field]) for r in subset if r[field] != ""]
        assert len(values) == int(summary[field+"_n"])
        if values:
            assert abs(float(summary[field+"_mean"]) - sum(values)/len(values)) < .00501
        else:
            assert not summary[field+"_mean"]
pages = PdfReader(pdf).pages
assert len(pages) == 13, len(pages)
for i, p in enumerate(pages):
    assert abs(float(p.mediabox.width)-1350)<1 and abs(float(p.mediabox.height)-960)<1
    assert 'MIYU' in p.extract_text(), i
print(json.dumps(dict(pdfPages=len(pages), csvRows=len(ledger), csvGroups=len(groups),
                      pdfSHA256=hashlib.sha256(pdf.read_bytes()).hexdigest())))
`, pending], { encoding: "utf8" });
  if (check.error) throw check.error;
  assert.equal(check.status, 0, check.stderr);
  return JSON.parse(check.stdout);
}

async function main() {
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage({offline: true, viewport: {width: 1800, height: 1280}});
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    page.on("request", request => {
      if (/^https?:/.test(request.url())) errors.push(request.url());
    });
    await page.goto(pathToFileURL(file(".html")).href);
    await page.evaluate(() => document.fonts.ready);
    const studyDigest = createHash("sha256").update(fs.readFileSync(path.join(root, "tasks.json")))
      .update(fs.readFileSync(path.join(root, "reviewed.json"))).digest("hex");
    assert.equal(await page.locator('meta[name="study-digest"]').getAttribute("content"), studyDigest);
    const images = page.locator("figure img");
    assert.equal(await images.count(), expectedImages);
    assert.equal(await page.locator("section").count(), 13);
    assert.equal(await page.locator("figure").count(), 84);
    await page.locator("#toggle").click();
    assert.equal(await page.locator(".grade strong").first().isVisible(), false);
    await page.locator("#toggle").click();
    if (expectedImages) {
      await images.first().click();
      assert(await page.locator("dialog").isVisible());
      await page.locator("#zoom").click();
      assert(await page.locator("#stage.full").count());
      await page.keyboard.press("ArrowRight");
      assert((await page.locator("#position").textContent())
        .includes(Math.min(2, expectedImages) + " / " + expectedImages));
      await page.keyboard.press("ArrowLeft");
      await page.keyboard.press("Escape");
      assert(!(await page.locator("dialog").isVisible()));
    }
    await page.evaluate(() => document.activeElement.blur());
    await page.emulateMedia({media: "print"});
    const metrics = await page.evaluate(() => {
      const dims = node => node.getBoundingClientRect();
      const issues = [];
      const sheets = [...document.querySelectorAll("section")];
      for (const [i, sheet] of sheets.entries()) {
        const footer = sheet.querySelector("footer");
        if (dims(footer.previousElementSibling).bottom > dims(footer).top) issues.push(sheet.id + ":footer");
        if (sheet.scrollHeight > 1280 || sheet.scrollWidth > 1800) issues.push(sheet.id + ":page");
        for (const el of sheet.querySelectorAll("figure,article,aside,.brief,.bar,.grade,.intro,.value")) {
          if (el.scrollWidth > el.clientWidth + 1 || el.scrollHeight > el.clientHeight + 1) {
            issues.push([sheet.id, el.className || el.tagName, el.scrollWidth, el.scrollHeight]);
          }
        }
        if (!i) continue;
        const figures = sheet.querySelectorAll("figure");
        if (figures.length !== 7) issues.push(sheet.id + ":trials");
        for (const fig of figures) {
          if (dims(fig).bottom > dims(fig.closest("article,aside")).bottom + 1) {
            issues.push([sheet.id, fig.dataset.code, "caption overflow"]);
          }
          const img = fig.querySelector("img");
          if (!img) continue;
          if (!img.complete || !img.naturalWidth || getComputedStyle(img).objectFit !== "contain") {
            issues.push(img.alt);
          }
        }
      }
      return {images: document.querySelectorAll("figure img").length, issues};
    });
    assert.deepEqual(errors, []);
    assert.deepEqual(metrics.issues, []);
    await page.pdf({path: pending, printBackground: true, preferCSSPageSize: true});
    const result = {...verifyExport(), ...metrics, studyDigest, chromium: browser.version(), offline: true};
    fs.renameSync(pending, file(".pdf"));
    fs.writeFileSync(file("-check.json"), JSON.stringify(result, null, 2) + "\n");
    console.log(result);
  } finally {
    if (fs.existsSync(pending)) fs.unlinkSync(pending);
    await browser.close();
  }
}
main().catch(error => {console.error(error); process.exitCode = 1;});
