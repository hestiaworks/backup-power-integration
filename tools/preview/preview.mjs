#!/usr/bin/env node
/**
 * Render the Backup power page against a stand-in Home Assistant (fixture.js) and take its
 * picture, at desktop width and at 390 px (iPhone 13, WebKit, the notch's 47 px in place of
 * env(safe-area-inset-top)).
 *
 *   NODE_PATH=<dir with playwright> node tools/preview/preview.mjs --tab Now --state later --out /tmp/now
 *
 * --state     what the module is doing (see fixture.js); --problems all|none
 * --retry     with --state retrying: outage | no_cut | after_restore
 * --test      the test question under Settings › Who is asked: idle | waiting | answered | cancelled | expired
 * --old       any value: the battery's readings are 55 min old
 * --click     a selector inside the page to click after it settles (repeatable, comma-separated)
 * --measure   a selector whose box is reported after the clicks (a popover)
 * --only      desktop | phone
 * Writes <out>-desktop.png and <out>-phone.png and prints, per width, the page's scrollWidth,
 * anything that sticks out past the screen, and the measured box. It proves the page renders
 * and how it looks, not that the websocket is right.
 */
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";
import { resolve, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const { webkit, devices } = require("playwright");
const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = resolve(HERE, "../../custom_components/backup_power/frontend");
const args = process.argv.slice(2);
const opt = (n, d) => { const i = args.indexOf(`--${n}`); return i >= 0 ? args[i + 1] : d; };
const tab = opt("tab", "Now");
const out = opt("out", "/tmp/backup-power");
const clicks = (opt("click", "") || "").split(",").map((s) => s.trim()).filter(Boolean);
const measure = opt("measure", "");
const only = opt("only", "");
// Fonts as data URIs: a page loaded with setContent may not read file:// URLs.
const source = readFileSync(resolve(ROOT, "backup-power-page.js"), "utf8").replace(
  /url\('\/backup_power\/frontend\/fonts\/([^']+)'\)/g,
  (_m, f) => `url('data:font/woff2;base64,${readFileSync(resolve(ROOT, "fonts", f)).toString("base64")}')`);
const html = (page) => `<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><body style="margin:0;background:#0E1012">
<script>window.PREVIEW_STATE=${JSON.stringify(opt("state", "later"))};window.PREVIEW_PROBLEMS=${JSON.stringify(opt("problems", ""))};window.PREVIEW_RETRY=${JSON.stringify(opt("retry", "outage"))};window.PREVIEW_TEST=${JSON.stringify(opt("test", "idle"))};window.PREVIEW_OLD=${JSON.stringify(opt("old", ""))};</script>
<script>${readFileSync(resolve(HERE, "fixture.js"), "utf8")}</script>
<script>${page}</script>
<backup-power-page></backup-power-page>
<script>const el=document.querySelector('backup-power-page'); el.hass=window.PREVIEW_HASS;
setTimeout(()=>{ if (${JSON.stringify(tab)}!=='Now') el._set({tab:${JSON.stringify(tab)}}); }, 300);
setTimeout(()=>{ ${opt("js", "")} ; el._render(); }, 900);</script>`;
const browser = await webkit.launch();
const sizes = [["desktop", { viewport: { width: 1280, height: 900 } }], ["phone", devices["iPhone 13"]]].filter(([n]) => !only || n === only);
for (const [name, ctx] of sizes) {
  const context = await browser.newContext(ctx);
  const p = await context.newPage();
  // On a phone the notch is there: 47 px, as an iPhone 13 has it.
  const page = name === "phone" ? source.replaceAll("env(safe-area-inset-top, 0px)", "47px") : source;
  await p.setContent(html(page), { waitUntil: "load" });
  await p.waitForTimeout(1400);
  for (const sel of clicks) {
    await p.evaluate((s) => { const t = document.querySelector("backup-power-page").shadowRoot.querySelector(s); if (!t) throw new Error("no " + s); t.scrollIntoView({ block: "center" }); t.click(); }, sel);
    await p.waitForTimeout(450);
  }
  const report = await p.evaluate((m) => {
    const root = document.querySelector("backup-power-page").shadowRoot;
    const vw = window.innerWidth;
    // Anything wider than the screen, not counting what sits inside a box that scrolls or clips sideways.
    const clipped = (el) => { for (let a = el.parentElement; a; a = a.parentElement) { const o = getComputedStyle(a).overflowX; if (o === "auto" || o === "scroll" || o === "hidden" || o === "clip") return a.closest(".bp") !== a; } return false; };
    const over = [...root.querySelectorAll("*")].filter((e) => { const r = e.getBoundingClientRect(); return r.width && (r.right > vw + 0.5 || r.left < -0.5) && !clipped(e); })
      .slice(0, 8).map((e) => `${e.tagName.toLowerCase()}.${[...e.classList].join(".")} ${Math.round(e.getBoundingClientRect().left)}…${Math.round(e.getBoundingClientRect().right)}`);
    const box = m ? root.querySelector(m)?.getBoundingClientRect() : null;
    return { vw, scrollWidth: document.documentElement.scrollWidth, over, box: box ? { left: Math.round(box.left), right: Math.round(box.right), fromRight: Math.round(vw - box.right), width: Math.round(box.width) } : m ? "not found" : null };
  }, measure);
  await p.screenshot({ path: `${out}-${name}.png`, fullPage: !measure });
  console.log(name, JSON.stringify(report));
  await context.close();
}
await browser.close();
