// Exercise the real client and server with a local google.script.run bridge.
const {chromium} = require("playwright-core");
const {fixture,member,organizer,seed} = require("./league-fixture.cjs");
const assert = require("node:assert/strict");
const path = require("node:path");
const fs = require("node:fs");

async function verify(browser) {
  const app = fixture();
  seed(app,199);
  const page = await browser.newPage({viewport:{width:320,height:640}, hasTouch:true});
  page.setDefaultTimeout(3000);
  const errors = [];
  page.on("pageerror", err => errors.push(err.message));
  await page.route("**/*", route => {
    if(route.request().url() === "https://league.test/") {
      return route.fulfill({contentType:"text/html",body:fs.readFileSync(
        path.join(__dirname,"../apps-script/LeagueUI.html"),"utf8")});
    }
    errors.push("Unexpected network request");
    return route.abort();
  });
  await page.exposeFunction("callServer",(code,req) => app.call(req.action,req,code));
  await page.addInitScript(() => {
    window.google = {script:{run:{
      withSuccessHandler(success){
        return {withFailureHandler(failure){
          return {league(code, req){window.callServer(code,req).then(success,failure);}};
        }};
      }
    }}};
  });
  await page.clock.install();
  await page.goto("https://league.test/");
  const login = async code => {
    await page.fill("#code",code);
    await page.click("#signin button");
    await page.waitForSelector("#ballot");
  };
  await login(member);
  assert.equal(await page.isVisible('[data-page="standings"]'),false);
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),true);
  await page.click("#left");
  await page.click("#undo");
  assert.equal(app.call("start").status.votes,199);
  await page.click("#right");
  await page.clock.fastForward(8100);
  await page.waitForSelector("#ballot");
  assert.equal(app.call("start").status.credits,1);
  await page.click('[data-page="reveal"]');
  await page.click("#spend");
  await page.waitForFunction(() => document.getElementById("result").textContent.includes("Tier"));
  assert.equal(app.call("start").status.credits,0);
  await page.click('[data-page="teams"]');
  await page.waitForSelector("#lineup li");
  assert.equal(await page.locator("#lineup li").count(),5);
  await page.click("#exit");
  await login(organizer);
  await page.click('[data-page="standings"]');
  await page.waitForSelector("#ranking li");
  assert.equal(await page.locator("#ranking li").count(),30);
  await page.click("#exit");
  assert.equal(await page.textContent("#ranking"),"");
  assert.equal(await page.evaluate(() => localStorage.length+sessionStorage.length),0);
  assert.deepEqual(errors,[]);
  console.log("Passed mobile sign-in, undo, vote, reveal, teams, organizer view and sign-out.");
}

(async () => {
  const browser = await chromium.launch({executablePath:process.env.CHROME});
  try { await verify(browser); } finally { await browser.close(); }
})().catch(err => {console.error(err); process.exitCode=1;});
