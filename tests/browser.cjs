// Run with Node, playwright-core and a local Chromium executable.
// All network traffic is intercepted, including forms, fonts and Sheets.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const {chromium} = require("playwright-core");
const origin = "https://local.test/";
const assets = ["index.html", "teams.html", "matchmaker.css", "rater.css"];
const fixture = name => fs.readFileSync(path.join(__dirname, "..", name), "utf8");

async function run(browser) {
  const page = await browser.newPage({viewport:{width:375, height:812}, hasTouch:true});
  page.setDefaultTimeout(4000);
  const errors = [], posts = [];
  page.on("pageerror", error => errors.push(error.stack));
  page.on("console", message => {
    if(message.type() === "error") errors.push(message.text());
  });
  await page.route("**/*", route => {
    const req = route.request();
    const asset = assets.find(name => req.url() === origin + name);
    if(asset) return route.fulfill({
      contentType: asset.endsWith(".css") ? "text/css" : "text/html", body:fixture(asset)
    });
    const photo = req.url().slice(origin.length);
    if(req.url().startsWith(origin) && /^photos\/[a-z0-9-]+\.jpg$/.test(photo)) {
      return route.fulfill({contentType:"image/jpeg", path:path.join(__dirname,"..",photo)});
    }
    if(req.method() === "POST") {
      if(!req.url().startsWith("https://docs.google.com/forms/") || req.headers().referer){
        errors.push("Unexpected form destination or referrer");
      }
      posts.push(new URLSearchParams(req.postData()));
    }
    else if(!req.url().startsWith("https://fonts.googleapis.com/")) errors.push(req.url());
    return route.fulfill({contentType:req.method() === "POST" ? "text/html" : "text/css",body:""});
  });
  async function fits(label) {
    for(const width of [320, 375, 768, 1280]){
      await page.setViewportSize({width, height:812});
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
      assert.equal(overflow, 0, label + " overflow at " + width);
    }
    await page.setViewportSize({width:375, height:812});
  }
  try {
    await page.goto(origin + "index.html");
    assert.deepEqual(errors, []);
    await page.evaluate(() => {
      localStorage.setItem("raiderH2HRaterName","Old name");
      localStorage.setItem("raiderH2HRecentPicks","private");
      localStorage.setItem("raiderH2HRaterCount","49");
    });
    await page.reload();
    assert.equal(await page.evaluate(() => anonymous && !localStorage.raiderH2HRaterName &&
      !localStorage.raiderH2HRecentPicks && typeof RATINGS === "undefined"), true);
    assert.equal(await page.evaluate(async () => {
      await Promise.all([...portraits.values()].map(img => img.decode()));
      for(const name of Object.values(POOLS).flat()){
        setAvatar(els.initialA, name);
        const photo = els.initialA.nextElementSibling;
        if (portraitFiles[name]) {
          if (!photo || photo.hidden || !photo.naturalWidth ||
              photo.getAttribute("src") !== portraitFiles[name]) return false;
        } else if (photo || els.initialA.textContent !== initials(name)) return false;
      }
      const faces = [...document.querySelectorAll("#masthead .vowel")];
      return faces.length === 5 && faces.every(el =>
        getComputedStyle(el).backgroundImage.includes("/photos/"));
    }), true);
    await page.mouse.move(350, 120);
    await page.waitForFunction(() => parseFloat(els.masthead.style.getPropertyValue("--face-x")) > 0);
    await page.emulateMedia({reducedMotion:"reduce"});
    await page.waitForFunction(() => !els.masthead.style.getPropertyValue("--face-x"));
    await page.emulateMedia({reducedMotion:"no-preference"});
    await page.click("#dealBtn");
    assert.equal(await page.evaluate(() => ["A", "B"].every(side => {
      const photo = document.querySelector("#card" + side + " .player-photo");
      return photo?.getAttribute("src") === portraitFiles[current[side.toLowerCase()]];
    })), true);
    await fits("Voting");
    await page.click("#cardA");
    assert.equal(await page.isVisible("#milestoneCard"),true);
    await page.click("#undoBtn");
    assert.equal(await page.textContent("#countNum"), "49");
    assert.equal(posts.length, 0);
    await page.click('[data-mode="named"]');
    await page.fill("#raterName", "Test Voter");
    assert.equal(await page.evaluate(() => JSON.stringify(localStorage).includes("Test Voter") ||
      document.querySelector("#fallbackLink").href.includes("Test")), false);
    await page.click('[data-mode="anonymous"]');
    await page.evaluate(() => { HOLD_MS = 0; });
    await page.click("#tieBtn");
    await page.waitForFunction(() => !submitInFlight);
    assert.equal(posts.length, 1);
    assert.equal(posts[0].get("entry.263472055"), "");
    assert.equal(posts[0].get("entry.2030346607"), "About equal");
    await page.click('[data-mode="named"]');
    await page.fill("#raterName", "Test Voter");
    await page.click('[data-pool="Women"]');
    await page.click("#cardB");
    await page.waitForFunction(() => !submitInFlight);
    assert.equal(posts.length, 2);
    assert.equal(posts[1].get("entry.263472055"), "Test Voter");
    assert.equal(posts[1].get("entry.2030346607"), "Player B");
    await page.evaluate(() => localStorage.setItem("raider-matchmaker:scores:v1",
      JSON.stringify({reporter:"Old reporter",comps:{}})));
    await page.goto(origin+"teams.html");
    assert.equal(await page.evaluate(() => JSON.stringify(localStorage).includes("Old reporter")), false);
    assert.deepEqual(errors, []);
    await fits("Teams");
    await page.click("#tab-pool");
    await fits("Player pool");
    await page.click("#tab-teams");
    const baseline = await page.evaluate(() => ({
      sizes: teams.map(team => team.length),
      share: base64UrlEncodeBytes(packCompV3()),
      saved: localStorage.getItem(STORAGE_KEY),
      roster: BASE_PLAYER_ORDER.filter(name => !isExt(name))
    }));
    assert.deepEqual(baseline.sizes,[6,6,6,6,6]);
    const ratings = Object.fromEntries(baseline.roster.map((name,i) => [name,Array(8).fill(817+i*11)]));
    const load = data => page.setInputFiles("#ratings-file", {
      name:"private.json", mimeType:"application/json", buffer:Buffer.from(JSON.stringify(data))
    });
    await page.click("#ratings-mode");
    await load(ratings);
    await page.waitForFunction(() => hasLocalRatings);
    await fits("Private ratings");
    const state = await page.evaluate(() => ({
      share:base64UrlEncodeBytes(packCompV3()),
      saved:localStorage.getItem(STORAGE_KEY),
      first:BASE_RATINGS[BASE_PLAYER_ORDER.find(name => !isExt(name))].overall
    }));
    assert.equal(state.first,817);
    assert.equal(state.share,baseline.share);
    assert.equal(state.saved,baseline.saved);
    await load({});
    await page.waitForFunction(() => document.getElementById("ratings-status").textContent.includes("Could not"));
    assert.equal(await page.evaluate(() => hasLocalRatings),true);
    await page.click("#generate-btn");
    await page.click("#clear-ratings");
    assert.equal(await page.evaluate(() => BASE_PLAYER_ORDER.every(n => SNAPSHOT.players[n].adj === 0)),true);
    assert.equal(await page.evaluate(() => decodeComp("a".repeat(4097)) || decodeComp("#c2=abcdefgh")),null);
    assert.deepEqual(await page.evaluate(code => decodeComp(code).t.map(t => t.length), baseline.share),baseline.sizes);
    const before = await page.evaluate(() => publicTeams());
    page.once("dialog", dialog => dialog.dismiss());
    await page.evaluate(code => { location.hash="c3="+code; },baseline.share);
    await page.waitForFunction(() => !location.hash);
    assert.deepEqual(await page.evaluate(() => publicTeams()), before);
    page.once("dialog", dialog => dialog.accept());
    await page.evaluate(code => { location.hash="c3="+code; },baseline.share);
    await page.waitForFunction(() => sharedComp);
    assert.equal(await page.evaluate(() => base64UrlEncodeBytes(packCompV3())),baseline.share);
    assert.deepEqual(errors, []);
    assert.equal(posts.length,2);
    if(!await page.isVisible("#score-reporter")) await page.click('[data-action="toggle-scores"]');
    await page.fill("#score-reporter","Test Reporter");
    const row = page.locator("[data-score-match]").first();
    await row.locator('[data-score-input][data-side="a"]').fill("21");
    await row.locator('[data-score-input][data-side="b"]').fill("13");
    await row.locator('[data-action="report-score"]').click();
    await page.waitForSelector(".score-msg.reported");
    assert.equal(posts.length,3);
    assert.equal(posts[2].get("entry.1168485422"), "Test Reporter");
    assert.equal(await page.evaluate(() => JSON.stringify(localStorage).includes("Test Reporter")),false);
    await page.evaluate(() => {
      const entry = Object.values(scoreStore.comps[scoreCompKey()].matches)[0];
      entry.a = "<i>invalid</i>";
      renderScores();
    });
    assert.equal(await page.locator(".score-msg.reported").count(),0);
    await page.click("#tab-pool");
    await page.click("#add-dropin-btn");
    await page.fill("#dropin-name","Guest Player");
    await page.click("#dropin-submit");
    assert.equal(await page.evaluate(() => decodeComp(base64UrlEncodeBytes(packCompV3())).d[0].name), "Guest Player");
    await fits("Drop-in");
    await page.reload();
    assert.equal(await page.evaluate(() => hasLocalRatings), false);
    assert.deepEqual(errors, []);
    console.log("Passed voting, undo, privacy, local ratings, sharing, scoring, drop-ins and layout checks.");
  } finally {
    if(errors.length) console.error(errors);
  }
}
(async () => {
  const browser = await chromium.launch({executablePath:process.env.CHROME});
  try { await run(browser); } finally { await browser.close(); }
})().catch(error => {console.error(error); process.exitCode = 1;});
