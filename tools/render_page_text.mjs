import { chromium } from "playwright";

const url = process.argv[2];
const waitMs = Number(process.argv[3] || "8000");

if (!url) {
  console.error(JSON.stringify({ error: "missing_url" }));
  process.exit(2);
}

let browser;

try {
  browser = await chromium.launch({ headless: true });
  const page = await browser.newPage({
    viewport: { width: 1440, height: 1200 },
    userAgent:
      "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 " +
      "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
  });
  await page.goto(url, { waitUntil: "domcontentloaded", timeout: 30000 });
  await page.waitForTimeout(waitMs);
  const text = await page.locator("body").innerText({ timeout: 10000 });
  console.log(
    JSON.stringify({
      url: page.url(),
      title: await page.title().catch(() => ""),
      text,
    })
  );
} catch (error) {
  console.error(
    JSON.stringify({
      error: error && error.name ? error.name : "render_failed",
      message: error && error.message ? String(error.message).slice(0, 500) : "",
    })
  );
  process.exit(1);
} finally {
  if (browser) {
    await browser.close().catch(() => {});
  }
}
