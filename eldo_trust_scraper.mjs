const fs = await import("fs");

const outPath = process.env.ELDO_KOREIT_OUT || "C:\\Users\\JHLEE\\.gemini\\antigravity\\auction-dashboard\\eldo_koreit_cache.json";
console.log("[ELDO] Starting Koreit scraper...");

const task = await taskSpace("koreit-auction-sync");
const page = task.page("p1");

const baseUrl = "https://www.koreit.co.kr/land-trust/sale/short-notice";
console.log("[ELDO] Navigating to", baseUrl);
await page.goto(baseUrl);
await page.waitForTimeout(3500);

const collected = [];
const seenNos = new Set();

const maxPages = 14;
for (let p = 1; p <= maxPages; p++) {
  const rows = await page.evaluate(() => {
    return Array.from(document.querySelectorAll("table tbody tr")).map(tr => {
      return Array.from(tr.querySelectorAll("td")).map(td => (td.innerText || "").replace(/\s+/g, " ").trim());
    });
  });

  console.log(`[ELDO] Page ${p}: ${rows ? rows.length : 0} rows`);
  if (!rows || rows.length === 0) break;

  let addedOnPage = 0;
  for (const tds of rows) {
    if (tds.length < 4) continue;
    const [no, status, title, regDate] = tds;
    if (!no || seenNos.has(no)) continue;
    seenNos.add(no);
    addedOnPage++;
    if (/완료|종료|낙찰|취하|취소/.test(status)) continue;
    collected.push({ no, status, title, regDate, url: baseUrl });
  }

  if (addedOnPage === 0 || rows.length < 15) break;

  const nextPageStr = String(p + 1);
  const moved = await page.evaluate((targetNum) => {
    // pagination 영역 내부의 숫자 링크 우선 검색
    const allLinks = Array.from(document.querySelectorAll("a, button"));
    const numBtn = allLinks.find(el => {
      const t = (el.innerText || "").trim();
      if (t !== targetNum) return false;
      const pEl = el.parentElement;
      return pEl && (pEl.querySelectorAll("a, button").length >= 3 || /page|paging/i.test(pEl.className || ""));
    });
    if (numBtn) {
      numBtn.click();
      return "num:" + targetNum;
    }
    const nextBtn = document.querySelector("a.next_btn, button.next_btn");
    if (nextBtn && !nextBtn.classList.contains("disabled")) {
      nextBtn.click();
      return "next_btn";
    }
    return "none";
  }, nextPageStr);

  console.log(`[ELDO] Move to page ${p + 1}: ${moved}`);
  if (moved === "none") break;
  await page.waitForTimeout(1000);
}

fs.writeFileSync(outPath, JSON.stringify(collected, null, 2), "utf-8");
console.log(JSON.stringify({ ok: true, trust: "한국토지신탁", activeCount: collected.length, totalScanned: seenNos.size, outPath }));

await task.done();
