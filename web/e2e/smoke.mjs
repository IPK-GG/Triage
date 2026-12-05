/**
 * Browser E2E smoke for the Triage console.
 *
 * Uses the locally installed Microsoft Edge via playwright-core, so no browser
 * download is needed. Requires the API server on BASE_URL (default :8000).
 *
 *   node e2e/smoke.mjs
 *   EDGE_PATH="C:\\...\\msedge.exe" BASE_URL=http://127.0.0.1:8000 node e2e/smoke.mjs
 */
import { existsSync } from "node:fs";
import { mkdir } from "node:fs/promises";
import { chromium } from "playwright-core";

const BASE = process.env.BASE_URL ?? "http://127.0.0.1:8000";
const SHOTS = process.env.E2E_SHOTS ?? "../sandbox_tmp/e2e";
const CANDIDATES = [
  process.env.EDGE_PATH,
  "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe",
  "C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe",
].filter(Boolean);

const failures = [];
const consoleErrors = [];

function pass(label) {
  console.log(`  ok  ${label}`);
}

function fail(label, detail) {
  failures.push(`${label}: ${detail}`);
  console.log(`  FAIL ${label}: ${detail}`);
}

function check(condition, label, detail = "") {
  if (condition) pass(label);
  else fail(label, detail || "assertion failed");
}

async function expectText(page, text, label) {
  try {
    await page.getByText(text, { exact: false }).first().waitFor({ timeout: 5000 });
    pass(label);
  } catch {
    fail(label, `text not found: ${text}`);
  }
}

const edge = CANDIDATES.find((path) => existsSync(path));
if (!edge) {
  console.error("No Edge executable found. Set EDGE_PATH.");
  process.exit(2);
}

await mkdir(SHOTS, { recursive: true });
const browser = await chromium.launch({
  executablePath: edge,
  headless: true,
  args: ["--no-sandbox", "--disable-gpu"],
});
const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
const page = await context.newPage();

page.on("console", (message) => {
  if (message.type() !== "error") return;
  const text = message.text();
  if (text.includes("favicon")) return;
  consoleErrors.push(text);
});
page.on("pageerror", (error) => consoleErrors.push(`pageerror: ${error.message}`));

try {
  console.log(`base ${BASE}`);

  // 1. runs list
  await page.goto(`${BASE}/runs`, { waitUntil: "networkidle" });
  await expectText(page, "评测运行", "runs: heading");
  const rows = page.locator(".runs-table tbody tr");
  check((await rows.count()) === 4, "runs: 4 rows", `got ${await rows.count()}`);
  await expectText(page, "70.7%", "runs: final pass rate");
  await page.screenshot({ path: `${SHOTS}/e2e-runs.png` });

  // 2. run detail (baseline)
  await page.goto(`${BASE}/runs/run_9b1a3d5d0ef04831`, { waitUntil: "networkidle" });
  await expectText(page, "baseline", "run: agent name");
  await expectText(page, "41.4%", "run: pass@1");
  await expectText(page, "95% CI", "run: confidence interval");
  await expectText(page, "68 条失败", "run: attribution total");
  await expectText(page, "0.507", "run: judge kappa");
  await expectText(page, "simple_full", "run: family table");

  // family filter narrows the trace table to that family
  await page.selectOption('select[aria-label="按任务族筛选"]', "delivered_shipping");
  await page.waitForTimeout(600);
  const filteredRows = await page.locator(".trace-table tbody tr").count();
  check(filteredRows === 6, "run: family filter (delivered_shipping = 6)", `rows=${filteredRows}`);
  await page.screenshot({ path: `${SHOTS}/e2e-run.png`, fullPage: true });

  // 3. click a trace row -> trace page
  await page.locator(".trace-table tbody tr").first().click();
  await page.waitForURL(/\/traces\//, { timeout: 5000 });
  await expectText(page, "Span 树", "trace: span tree");
  await expectText(page, "归因", "trace: attribution");
  const kinds = await page.locator(".kind").count();
  check(kinds > 0, "trace: span kind badges", `count=${kinds}`);
  await page.screenshot({ path: `${SHOTS}/e2e-trace.png`, fullPage: true });

  // 4. diff
  await page.goto(
    `${BASE}/diff?base=run_9b1a3d5d0ef04831&head=run_f339baf0eb794b1f`,
    { waitUntil: "networkidle" },
  );
  await expectText(page, "Run 对比", "diff: heading");
  await expectText(page, "+29.3 pp", "diff: pass@1 delta");
  await expectText(page, "delivered_shipping", "diff: family row");
  await page.screenshot({ path: `${SHOTS}/e2e-diff.png`, fullPage: true });

  // 5. report markdown
  await page.goto(`${BASE}/reports/run_9b1a3d5d0ef04831`, { waitUntil: "networkidle" });
  await expectText(page, "评测报告", "report: heading");
  check((await page.locator(".markdown h1").count()) > 0, "report: markdown rendered");

  // 6. playground: chat with the agent, inspect steps and world state
  await page.goto(`${BASE}/playground`, { waitUntil: "networkidle" });
  await page.locator(".quick-prompt").first().waitFor({ timeout: 10000 });
  await page.locator(".quick-prompt").first().click();
  await page.locator(".chat-thinking").waitFor({ state: "detached", timeout: 15000 });
  await page.locator(".chat-assistant .chat-bubble").last().waitFor({ timeout: 5000 });
  const answer = (await page.locator(".chat-assistant .chat-bubble").last().innerText()).trim();
  check(answer.includes("O3001"), "playground: answer references O3001", answer.slice(0, 80));
  await page.locator(".step-row").first().waitFor({ timeout: 5000 });
  const stepCount = await page.locator(".step-row").count();
  check(stepCount >= 5, "playground: ReAct steps rendered", `steps=${stepCount}`);
  const refundCount = await page.locator(".refund-list li").count();
  check(refundCount === 2, "playground: world state has 2 refunds", `refunds=${refundCount}`);
  await page.screenshot({ path: `${SHOTS}/e2e-playground.png`, fullPage: true });

  // switch to the deliberately broken baseline: same request, over-refund
  await page.selectOption('select[aria-label="选择 Agent 版本"]', "baseline");
  await page.locator(".quick-prompt").first().waitFor({ timeout: 10000 });
  await page.locator(".quick-prompt").nth(1).click();
  await page.locator(".chat-thinking").waitFor({ state: "detached", timeout: 15000 });
  const baselineRefunds = await page.locator(".refund-list li").allInnerTexts();
  check(
    baselineRefunds.some((text) => text.includes("259.00")),
    "playground: baseline over-refunds 259.00 (no shipping policy)",
    baselineRefunds.join(" | "),
  );
  await page.screenshot({ path: `${SHOTS}/e2e-playground-baseline.png`, fullPage: true });

  // 7. keyboard navigation from runs list
  await page.goto(`${BASE}/runs`, { waitUntil: "networkidle" });
  await page.locator(".runs-table tbody tr").first().focus();
  await page.keyboard.press("Enter");
  await page.waitForURL(/\/runs\/run_/, { timeout: 5000 });
  pass("a11y: Enter opens a run");

  // 8. mobile layout: no horizontal overflow
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`${BASE}/runs/run_9b1a3d5d0ef04831`, { waitUntil: "networkidle" });
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  );
  check(overflow <= 1, "responsive: no horizontal overflow", `overflow=${overflow}px`);
  await page.screenshot({ path: `${SHOTS}/e2e-mobile.png`, fullPage: true });
} catch (error) {
  fail("e2e", error instanceof Error ? error.stack ?? error.message : String(error));
} finally {
  await browser.close();
}

if (consoleErrors.length > 0) {
  fail("console", `${consoleErrors.length} error(s): ${consoleErrors.slice(0, 3).join(" | ")}`);
} else {
  pass("console: no errors");
}

if (failures.length > 0) {
  console.error(`\nE2E FAILED (${failures.length})`);
  for (const failure of failures) console.error(` - ${failure}`);
  process.exit(1);
}
console.log("\nE2E OK");
