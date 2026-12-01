// Builds docs/Monster_Tamers_Report.pdf from docs/report/report.html with Chromium (Playwright).
//   NODE_PATH=$(npm root -g) node tools/build_report.js        (needs `playwright`, run from the repo root)
// If docs/report/img/scout.png exists, it is added as the Docker Scout figure.
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");
const root = process.cwd();
(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage();
  await page.goto("file://" + path.join(root, "docs", "report", "report.html"));
  if (fs.existsSync(path.join(root, "docs", "report", "img", "scout.png"))) {
    await page.evaluate(() => {
      document.querySelector("#scout").innerHTML =
        '<img class="wide" src="img/scout.png"><figcaption>Figure 4. Docker Scout overview of the built images.</figcaption>';
      document.querySelector(".note")?.remove();
    });
  }
  await page.pdf({
    path: path.join(root, "docs", "Monster_Tamers_Report.pdf"), format: "A4", printBackground: true,
    displayHeaderFooter: true, headerTemplate: "<span></span>",
    footerTemplate: '<div style="font-size:8px;width:100%;text-align:center;color:#667">Monster Tamers · final report · <span class="pageNumber"></span>/<span class="totalPages"></span></div>',
    margin: { top: "16mm", bottom: "16mm", left: "14mm", right: "14mm" },
  });
  await browser.close();
})();
