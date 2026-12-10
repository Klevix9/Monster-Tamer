// Renders docs/architecture.svg to docs/architecture.png (2x). Edit the SVG, then run:
//   NODE_PATH=$(npm root -g) node tools/render_architecture.js     (from the repo root)
const { chromium } = require("playwright");
const path = require("path");
(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1040, height: 830 }, deviceScaleFactor: 2 });
  await page.goto("file://" + path.join(process.cwd(), "docs", "architecture.svg"));
  await page.screenshot({ path: path.join(process.cwd(), "docs", "architecture.png") });
  await browser.close();
})();
