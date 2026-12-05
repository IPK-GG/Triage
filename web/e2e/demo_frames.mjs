/**
 * Capture key console screens for the README demo GIF.
 * Requires the Test environment on BASE_URL (default :8011).
 */
import { existsSync } from "node:fs";
import { mkdir } from "node:fs/promises";
import { chromium } from "playwright-core";

const BASE = process.env.BASE_URL ?? "http://127.0.0.1:8011";
const OUT = process.env.DEMO_DIR ?? "../sandbox_tmp/demo_frames";
const EDGE = [
  process.env.EDGE_PATH,
  "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe",
  "C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe",
].filter(Boolean).find((path) => existsSync(path));

if (!EDGE) {
  console.error("No Edge executable");
  process.exit(2);
}
await mkdir(OUT, { recursive: true });
const browser = await chromium.launch({ executablePath: EDGE, headless: true });
const context = await browser.newContext({ viewport: { width: 1280, height: 800 } });
const page = await context.newPage();
const shot = async (name) => {
  await page.waitForTimeout(500);
  await page.screenshot({ path: `${OUT}/${name}.png` });
  console.log("frame", name);
};

await page.goto(`${BASE}/runs`, { waitUntil: "networkidle" });
await shot("01-runs");

await page.goto(`${BASE}/runs/run_9b1a3d5d0ef04831`, { waitUntil: "networkidle" });
await shot("02-run");

await page.goto(
  `${BASE}/runs/run_9b1a3d5d0ef04831/traces/tr_1fea53eca3a84db7`,
  { waitUntil: "networkidle" },
);
await shot("03-trace");

await page.goto(
  `${BASE}/diff?base=run_9b1a3d5d0ef04831&head=run_f339baf0eb794b1f`,
  { waitUntil: "networkidle" },
);
await shot("04-diff");

await page.goto(`${BASE}/playground`, { waitUntil: "networkidle" });
await page.locator(".quick-prompt").first().click();
await page.locator(".chat-thinking").waitFor({ state: "detached", timeout: 20000 });
await shot("05-playground");

await page.selectOption('select[aria-label="选择 Agent 版本"]', "baseline");
await page.locator(".quick-prompt").nth(1).waitFor({ timeout: 10000 });
await page.locator(".quick-prompt").nth(1).click();
await page.locator(".chat-thinking").waitFor({ state: "detached", timeout: 20000 });
await shot("06-playground-baseline");

await page.goto(`${BASE}/reports/run_9b1a3d5d0ef04831`, { waitUntil: "networkidle" });
await shot("07-report");

await browser.close();
