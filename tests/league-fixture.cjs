const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const member = "1".repeat(64);
const organizer = "2".repeat(64);
const logName = "Log_aaaaaaaaaaaa";

function fixture() {
  const sheets = new Map(), properties = new Map();
  const book = {
    getSheetByName: name => sheets.get(name),
    insertSheet(name) {
      const rows = [];
      const sheet = {
        rows,
        getLastRow: () => rows.length,
        getLastColumn: () => Math.max(...rows.map(row => row.length)),
        getDataRange: () => ({getValues: () => rows}),
        appendRow: row => rows.push(row)
      };
      sheets.set(name, sheet);
      return sheet;
    }
  };
  let held = false, now = 10000000;
  function grant(code, id, role, player) {
    const hash = crypto.createHash("sha256").update(code).digest("hex");
    properties.set("invite_" + hash, JSON.stringify({id, role, player}));
  }
  grant(member,"aaaaaaaaaaaa","member","Person 0");
  grant(organizer,"bbbbbbbbbbbb","organizer");
  properties.set("LEAGUE_BOOK_ID","private");
  const sandbox = vm.createContext({
    Date: class extends Date { static now() {return now;} },
    Utilities: {
      DigestAlgorithm: {SHA_256:"sha256"},
      computeDigest: (algo, text) => Array.from(new Int8Array(crypto.createHash(algo).update(text).digest())),
      getUuid: () => crypto.randomUUID()
    },
    LockService:{getScriptLock: () => ({
      tryLock(){ if (held) return false; held = true; return true; },
      hasLock: () => held,
      releaseLock(){held = false;}
    })},
    PropertiesService:{getScriptProperties: () => ({
      getProperty: key => properties.get(key) ?? null,
      setProperty: (key, value) => properties.set(key, value)
    })},
    SpreadsheetApp:{openById: id => {
      assert.equal(id, "private");
      return book;
    },flush(){}}
  });
  vm.runInContext(fs.readFileSync(path.join(__dirname,"../apps-script/League.gs"), "utf8"),sandbox);
  const roster = book.insertSheet("Roster");
  roster.appendRow(["Player","Pool","In","Roles","Rookie","Serving","Passing","Setting","Hitting","Blocking","Digging","Communication","Energy"]);
  for(let i=0; i<30; i++) {
    roster.appendRow(["Person "+i,i<15?"Men":"Women",true,["S","MB","L"][i%3],i<=2, ...Array(8).fill(900+i*12)]);
  }
  const call = (action, args={}, code=member) => {
    const result = sandbox.league(code,{action,...args});
    assert.equal(held,false);
    return JSON.parse(JSON.stringify(result));
  };
  return {call,book,roster,properties,sandbox,advance(ms){now+=ms;}};
}

function seed(f, count) {
  f.call("start");
  const log = f.book.getSheetByName(logName);
  for(let i=0; i<count; i++) log.appendRow([1,"vote",crypto.randomUUID(),"Serving","Person 1","Person 2","Player A"]);
}

module.exports = {fixture,member,organizer,seed,logName};
