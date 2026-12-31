// Run the actual Apps Script functions in memory with synthetic player data.
const assert = require("node:assert/strict");
const test = require("node:test");

const {fixture,device,organizer,seed,pick,logName} = require("./league-fixture.cjs");

const other = "3".repeat(64);

test("any device can start, only organizers see standings, responses are allowlisted", () => {
  const f = fixture();
  const data = f.call("start");
  assert.deepEqual(Object.keys(data).sort(),["lastReveal","players","prompts","skills","status"]);
  assert.deepEqual(data.status,{votes:0,spent:0,credits:0,cost:200});
  assert(data.players.length === 30 && data.players.every(n => typeof n === "string"));
  assert.equal(f.call("standings",{role:"organizer"}).error,"denied");
  assert.equal(f.call("standings",{},organizer).standings[0].mean,1248);
  for(const token of ["", "short", null, {}]) assert.equal(f.call("start",{},token).error,"denied");
  for(const body of ["", "null", "[]", "{"]) assert.equal(f.post(body).error,"denied");
  assert.equal(f.call("journal_").error,"invalid");
  // Private helpers end in an underscore, so Google never exposes them.
  assert.deepEqual(Object.keys(f.sandbox).filter(n => typeof f.sandbox[n] === "function" && !n.endsWith("_") && n !== "Date").sort(),["doGet","doPost"]);
});

test("votes are validated, idempotent, once per pair and rate limited", () => {
  const f = fixture();
  const first = pick();
  assert.equal(f.call("vote",first).status.votes,1);
  assert.equal(f.call("vote",first).status.votes,1);
  assert.equal(f.call("vote",first,other).error,"invalid");
  assert.equal(f.call("vote",pick({a:"Person 2",b:"Person 1"})).status.votes,1);
  assert.equal(f.call("vote",pick({b:"Person 3"})).error,"busy");
  assert.equal(f.call("vote",pick(),other).status.votes,1);
  f.advance(1001);
  assert.equal(f.call("vote",pick({b:"Person 3"})).status.votes,2);
  f.advance(1001);
  for(const bad of [{id:"=1"},{id:undefined},{choice:"Person 1"},{a:"Nobody"},{b:"Person 1"},
                    {b:"Person 20"},{skill:"Unknown"},{skill:{}}]) {
    assert.equal(f.call("vote",pick({b:"Person 4",...bad})).error,"invalid",JSON.stringify(bad));
  }
  const rows = f.book.getSheetByName(logName).rows;
  assert.equal(rows.length,4);
  assert.deepEqual([...rows[1]].slice(0,7),[10000000,"vote",first.id,"Serving","Person 1","Person 2","Player A"]);
  assert(rows.slice(1).every(r => /^d[0-9a-f]{11}$/.test(r[7])));
  assert.notEqual(rows[1][7],rows[2][7]);
  assert(!JSON.stringify(rows).includes(device));
});

test("only this device's votes earn credit, one debit per request, pool ties share a tier", () => {
  const f = fixture();
  const request = {player:"Person 14",skill:"Passing",spent:0,credits:10,votes:200};
  seed(f,199);
  seed(f,200,other);
  assert.equal(f.call("reveal",request).error,"locked");
  assert.equal(f.call("vote",pick()).status.credits,1);
  assert.equal(f.call("reveal",{...request,skill:"Invalid"}).error,"invalid");
  assert.deepEqual(f.call("reveal",request),{tier:5,status:{votes:200,spent:1,credits:0,cost:200}});
  assert.equal(f.call("reveal",request).error,"stale");
  assert.deepEqual(f.call("start").lastReveal,{player:"Person 14",skill:"Passing",tier:5});
  assert.equal(f.call("start",{},other).lastReveal,null);
  f.roster.rows.slice(1).forEach(row => {row[6]=1000;});
  seed(f,200);
  assert.equal(f.call("reveal",{...request,spent:1,player:"Person 1"}).tier,5);
});

test("teams use only the fixed roster and return names, bad input fails closed", () => {
  const f = fixture();
  const {teams} = f.call("teams",{players:["Other"]});
  assert.equal(teams.length,5);
  assert(teams.every(t => t.length === 6 && t.every(n => typeof n === "string")));
  assert.deepEqual(teams.flat().sort(), f.roster.rows.slice(1).map(r => r[0]).sort());
  f.roster.rows[1][2] = false;
  assert.equal(f.call("teams").error,"attendance");
  f.roster.rows[1][5] = "bad";
  assert.deepEqual(f.call("vote",pick()),{error:"unavailable"});
});

test("superlatives need a matching prompt, rookie prompts stay within the eligible group", () => {
  const f = fixture();
  assert.equal(f.call("vote",pick({skill:"Best Hair",b:"Person 20"})).error,"invalid");
  const sheet = f.book.insertSheet("Prompts");
  sheet.appendRow(["Category","Question","Rookies"]);
  sheet.appendRow(["Best Hair","Who has the best hair?",false]);
  sheet.appendRow(["Rookie","Who gets the award?",true]);
  assert.deepEqual(f.call("start").prompts,["Best Hair","Rookie"]);
  assert.equal(f.call("vote",pick({skill:"Best Hair",b:"Person 20"})).status.votes,1);
  f.advance(1001);
  assert.equal(f.call("vote",pick({skill:"Rookie",b:"Person 3"})).error,"invalid");
  assert.equal(f.call("vote",pick({skill:"Rookie"})).status.votes,2);
});

test("unplayed skills do not affect Overall", () => {
  const f = fixture();
  f.roster.rows[1].fill("",5);
  f.roster.rows[2].fill("",5);
  f.roster.rows[2][5] = 1234;
  const {standings} = f.call("standings",{},organizer);
  assert.equal(standings.find(p => p.name === "Person 1").mean,1234);
  assert.deepEqual(standings.at(-1),{name:"Person 0",pool:"Men",mean:null});
});
