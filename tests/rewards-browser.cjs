// Exercise the voting page against the real server code, held in memory.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const {chromium} = require("playwright-core");
const {fixture,organizer,seed} = require("./league-fixture.cjs");
const root = path.join(__dirname,"..");
const origin = "https://local.test/";
const LEAGUE = "https://script.google.com/macros/s/test/exec";
const shots = process.env.SHOTS;

// Connect the page as an organizer would, then refresh its script hash.
function connected() {
  const html = fs.readFileSync(path.join(root,"index.html"),"utf8")
    .replace('var LEAGUE_URL = "";','var LEAGUE_URL = "' + LEAGUE + '";');
  assert(html.includes(LEAGUE));
  const hashes = [...html.matchAll(/<script>(.*?)<\/script>/gs)].map(m =>
    "'sha256-" + require("node:crypto").createHash("sha256").update(m[1]).digest("base64") + "'");
  return html.replace(/script-src '[^;]+;/, () => "script-src " + hashes.join(" ") + ";");
}

async function verify(browser) {
  const app = fixture(), errors = [], bodies = [];
  let drop = 0, down = false;
  const html = connected();
  const page = await browser.newPage({viewport:{width:320,height:740}, hasTouch:true});
  page.setDefaultTimeout(5000);
  page.on("pageerror", err => errors.push(err.message));
  page.on("console", msg => { if(/Content Security/.test(msg.text())) errors.push(msg.text()); });
  await page.route("**/*", route => {
    const req = route.request(), url = req.url();
    if(url === LEAGUE) {
      if(down) return route.abort();
      const body = JSON.parse(req.postData());
      bodies.push(req.postData());
      assert.match(req.headers()["content-type"],/^text\/plain/);
      app.advance(1001);
      const result = app.call(body.action,body,body.token);
      // Lose the response after the server has saved the pick.
      if(body.action === "vote" && drop-- > 0) return route.abort();
      return route.fulfill({contentType:"application/json",headers:{"access-control-allow-origin":"*"},body:JSON.stringify(result)});
    }
    if(url.startsWith(origin)) {
      const file = new URL(url).pathname.slice(1);
      return file ? route.fulfill({path:path.join(root,file)}) : route.fulfill({contentType:"text/html",body:html});
    }
    if(url.startsWith("https://fonts.")) return route.fulfill({contentType:"text/css",body:""});
    errors.push("Unexpected request " + url);
    return route.abort();
  });
  // Swap in the fictional roster, which the server knows.
  const ready = async () => {
    await page.waitForFunction(() => league);
    await page.evaluate(() => {
      HOLD_MS = 0; RETRY_MS = 10;
      POOLS.Men = Array.from({length:15},(_,i) => "Person "+i);
      POOLS.Women = Array.from({length:15},(_,i) => "Person "+(i+15));
    });
  };
  const fits = async () => assert.equal(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth),0);
  const line = () => page.textContent("#rewardLine");

  await page.goto(origin);
  await ready();
  assert.match(await line(),/200 more picks to unlock your first reveal/);
  assert.equal(await page.isVisible("#revealForm"),false);
  assert.equal(await page.isVisible("#standingsDetails"),false);
  const token = await page.evaluate(() => localStorage.raiderH2HDeviceToken);
  assert.match(token,/^[a-f0-9]{64}$/);
  seed(app,197,token);

  // The first pick's response is lost. The retry must not count it twice.
  await page.click("#dealBtn");
  assert.equal(await page.evaluate(() => current.superlative),false);
  drop = 1;
  await page.click("#cardA");
  await page.waitForFunction(() => league.votes === 198);
  // A pick the server never receives is reported and its pair can return.
  down = true;
  await page.click("#cardB");
  await page.waitForFunction(() => els.statusLine.textContent.startsWith("Could not save"));
  down = false;
  await page.click("#tieBtn");
  await page.waitForFunction(() => league.votes === 199);
  assert.match(await line(),/^1 more picks? /);

  // Progress survives a reload on the same device.
  await page.reload();
  await ready();
  assert.equal(await page.evaluate(() => league.votes),199);
  await page.click("#dealBtn");
  await page.click("#cardA");
  await page.waitForSelector("#revealForm:not([hidden])");
  await fits();
  if(shots) await page.locator("#rewards").screenshot({path:shots+"/reveal-ready.png"});
  await page.selectOption("#revealPlayer","Person 14");
  await page.selectOption("#revealSkill","Passing");
  await page.click("#revealBtn");
  await page.waitForSelector("#revealResult:not([hidden])");
  assert.equal(await page.textContent("#revealResult"),"Person 14 · Passing · Tier 5 of 5");
  assert.equal(await page.isVisible("#revealForm"),false);
  assert.match(await line(),/200 more picks to unlock your next reveal/);
  await page.click("#teamsDetails summary");
  await page.waitForSelector("#teamsList li");
  assert.equal(await page.locator("#teamsList li").count(),5);
  await fits();
  if(shots) await page.locator("#rewards").screenshot({path:shots+"/reveal-result.png"});

  // The organizer link works once per device and leaves the address bar.
  await page.goto(origin + "#organizer=" + organizer);
  await page.waitForFunction(() => !location.hash);
  await page.click("#standingsDetails summary");
  await page.waitForSelector("#standingsList li");
  assert.equal(await page.locator("#standingsList li").count(),30);
  await page.reload();
  assert.equal(await page.isVisible("#standingsDetails"),true);
  await page.click("#standingsDetails summary");
  await page.click("#forgetOrganizer");
  assert.equal(await page.isVisible("#standingsDetails"),false);
  assert.equal(await page.evaluate(() => localStorage.raiderH2HOrganizerToken),undefined);

  // The rater's own name never leaves the device.
  await page.evaluate(() => { setMe("Tori"); });
  assert(!bodies.some(b => b.includes("Tori")));
  assert.deepEqual(errors,[]);
  console.log("Passed device progress, retries, reveals, teams, organizer link and layout.");
}

(async () => {
  const browser = await chromium.launch({executablePath:process.env.CHROME});
  try { await verify(browser); } finally { await browser.close(); }
})().catch(err => {console.error(err); process.exitCode=1;});
