// Run the actual Apps Script functions in memory with synthetic player data.
const assert = require("node:assert/strict");
const vm = require("node:vm");
const test = require("node:test");

const {fixture,member,organizer,seed,logName} = require("./league-fixture.cjs");

test("authorization and response allowlists", () => {
  const f = fixture();
  assert.equal(f.call("start",{}, "3".repeat(64)).error,"denied");
  assert.equal(f.call("standings",{role:"organizer"}).error,"denied");
  assert.equal(f.call("standings",{},organizer).standings[0].mean,1248);
  const data = f.call("start");
  assert.deepEqual(Object.keys(data).sort(),["lastReveal","organizer","players","skills","status"]);
  assert.equal(data.players.length,30);
  assert(data.players.every(n => typeof n === "string"));
  assert.equal(data.organizer,false);
  assert.equal(f.call("journal_").error,"invalid");
  f.properties.clear();
  assert.equal(f.call("deal").error,"denied");
});

test("server-issued pair, recusal, expiry, replay and rate checks", () => {
  const f = fixture();
  const {deal} = f.call("deal");
  assert.deepEqual(Object.keys(deal).sort(),["a","b","id","question"]);
  assert.deepEqual(f.call("deal").deal,deal);
  assert(![deal.a,deal.b].includes("Person 0"));
  assert.equal(Number(deal.a.slice(7))<15,Number(deal.b.slice(7))<15);
  const vote = {id:deal.id,choice:"Player B",a:"Ignored",b:"Ignored",skill:"Ignored"};
  assert.equal(f.call("vote",vote,organizer).error,"stale");
  assert.equal(f.call("vote",{...vote,choice:"Unknown"}).error,"invalid");
  assert.equal(f.call("vote",vote).status.votes,1);
  assert.equal(f.call("vote",vote).error,"stale");
  const rows = f.book.getSheetByName(logName).rows;
  assert.deepEqual([...rows[1].slice(4)],[deal.a,deal.b,"Player B"]);
  const fresh = f.call("deal").deal;
  assert.equal(f.call("vote",{...vote,id:fresh.id}).error,"busy");
  f.advance(1500);
  const skipped = f.call("skip",{id:fresh.id}).deal;
  assert.notEqual(fresh.id,skipped.id);
  assert.equal(f.call("vote",{...vote,id:fresh.id}).error,"stale");
  f.advance(16*60*1000);
  assert.equal(f.call("vote",{...vote,id:skipped.id}).error,"stale");
  assert.equal(rows.length,2);
});

test("only accepted votes earn credit, one debit per request, pool ties share a tier", () => {
  const f = fixture();
  const request = {player:"Person 14",skill:"Passing",spent:0,credits:10,votes:200};
  seed(f,199);
  assert.equal(f.call("reveal",request).error,"locked");
  assert.equal(f.call("vote",{id:f.call("deal").deal.id,choice:"About equal"}).status.credits,1);
  assert.equal(f.call("reveal",{...request,skill:"Invalid"}).error,"invalid");
  assert.deepEqual(f.call("reveal",request),{tier:5,status:{votes:200,credits:0,spent:1}});
  assert.equal(f.call("reveal",request).error,"stale");
  assert.equal(f.call("start").status.spent,1);
  assert.deepEqual(f.call("start").lastReveal,{player:"Person 14",skill:"Passing",tier:5});
  assert.equal(f.call("start",{},organizer).lastReveal,null);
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
  assert.deepEqual(f.call("deal"),{error:"unavailable"});
});

test("optional rookie prompts stay within the eligible group", () => {
  const f = fixture();
  const sheet = f.book.insertSheet("Prompts");
  sheet.appendRow(["Category","Question","Rookies"]);
  sheet.appendRow(["Rookie","Who gets the award?",true]);
  vm.runInContext("Math.random = () => 0.01",f.sandbox);
  const {deal} = f.call("deal");
  assert.equal(deal.question,"Who gets the award?");
  assert.deepEqual([deal.a,deal.b].sort(),["Person 1","Person 2"]);
});

test("journal timestamps are UTC milliseconds and unplayed skills do not affect Overall", () => {
  const f = fixture();
  f.roster.rows[1].fill("",5);
  f.roster.rows[2].fill("",5);
  f.roster.rows[2][5] = 1234;
  const {standings} = f.call("standings",{},organizer);
  assert.equal(standings.find(p => p.name === "Person 1").mean,1234);
  assert.deepEqual(standings.at(-1),{name:"Person 0",pool:"Men",mean:null});
  const {deal} = f.call("deal");
  f.call("vote",{id:deal.id,choice:"Player A"});
  const rows = f.book.getSheetByName(logName).rows;
  assert.equal(rows[0][0],"Time (ms)");
  assert.equal(rows[1][0],10000000);
});
