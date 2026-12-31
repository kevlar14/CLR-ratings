// The voting page calls doPost. Keep every helper private with a trailing underscore.
const SITE_ = "https://kevlar14.github.io/CLR-ratings/";
const SKILLS_ = ["Serving", "Passing", "Setting", "Hitting", "Blocking", "Digging", "Communication", "Energy"];
const ROSTER_HEADER_ = ["Player", "Pool", "In", "Roles", "Rookie", ...SKILLS_];
const LOG_HEADER_ = ["Time (ms)", "Type", "Request", "Skill", "Player A", "Player B", "Result"];
const DEVICE_LOG_ = "Log_devices";
const DEVICE_HEADER_ = [...LOG_HEADER_, "Device"];
const REVEAL_COST_ = 200;

function doGet() {
  return HtmlService.createHtmlOutput('<p>Raider Rater has moved. <a target="_top" href="' + SITE_ + '">Open the voting page</a>.</p>')
    .setTitle("Raider Rater").addMetaTag("viewport", "width=device-width, initial-scale=1");
}

function doPost(event) {
  let request = null;
  try { request = JSON.parse(event.postData.contents); } catch (err) {}
  return ContentService.createTextOutput(JSON.stringify(league_(request)))
    .setMimeType(ContentService.MimeType.JSON);
}

function digest_(text) {
  return Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, text)
    .map(byte => ("0" + (byte & 255).toString(16)).slice(-2)).join("");
}

// The token is a random secret made by the browser. It identifies a device,
// never a person. Organizer tokens also have a grant in Script Properties.
function league_(request) {
  let lock;
  try {
    if (!request || typeof request.token !== "string" || !/^[a-f0-9]{64}$/.test(request.token)) {
      return {error: "denied"};
    }
    if (!["start", "vote", "reveal", "teams", "standings"].includes(request.action)) return {error: "invalid"};
    const properties = PropertiesService.getScriptProperties();
    const digest = digest_(request.token);
    if (request.action === "standings") {
      const grant = JSON.parse(properties.getProperty("invite_" + digest) || "null");
      if (!grant || grant.role !== "organizer") return {error: "denied"};
    }

    lock = LockService.getScriptLock();
    if (!lock.tryLock(5000)) return {error: "busy"};
    const book = SpreadsheetApp.openById(properties.getProperty("LEAGUE_BOOK_ID"));
    // The leading letter stops Sheets from reading an ID such as 12e4 as a number.
    const result = handle_(book, roster_(book), "d" + digest.slice(0, 11), request, Date.now());
    SpreadsheetApp.flush();
    return result;
  } catch (err) {
    // Do not return sheet names, configuration, credentials or exception details.
    return {error: "unavailable"};
  } finally {
    if (lock && lock.hasLock()) lock.releaseLock();
  }
}

function rows_(sheet, header, limit) {
  if (!sheet || sheet.getLastRow() < 1 || sheet.getLastRow() > limit + 1 ||
      sheet.getLastColumn() !== header.length) throw new Error("Invalid sheet shape");
  const data = sheet.getDataRange().getValues();
  if (!header.every((title, i) => data[0][i] === title)) throw new Error("Invalid header");
  return data.slice(1);
}

function roster_(book) {
  const names = new Set();
  const players = rows_(book.getSheetByName("Roster"), ROSTER_HEADER_, 100)
    .map(([name, pool, attending, roles, rookie, ...ratings]) => {
      if (typeof name !== "string" || !/^[\p{L}\p{N}][\p{L}\p{M}\p{N} .’'-]{0,39}$/u.test(name) ||
          names.has(name.toLowerCase()) || !["Men", "Women"].includes(pool) ||
          typeof attending !== "boolean" || typeof rookie !== "boolean" || typeof roles !== "string" ||
          !ratings.every(n => n === "" || (Number.isFinite(n) && n >= 0 && n <= 4000))) {
        throw new Error("Invalid roster");
      }
      names.add(name.toLowerCase());
      const tags = roles.split(/[, ]+/).filter(Boolean);
      if (!tags.every(tag => ["S", "MB", "L"].includes(tag))) throw new Error("Invalid role");
      // Match the Python engine. Only played skills count towards Overall.
      const played = ratings.filter(n => n !== "");
      const overall = played.length ? played.reduce((sum, n) => sum + n, 0) / played.length : null;
      return {name, pool, attending, tags, rookie, overall,
        ratings: ratings.map(n => n === "" ? 1000 : n)};
    });
  if (!players.length) throw new Error("Empty roster");
  return players.sort((a, b) => a.name.localeCompare(b.name));
}

// One private, append-only journal shared by every device. A single row is the
// source of truth for a vote or a debit, including after a lost response.
function journal_(book, device) {
  let sheet = book.getSheetByName(DEVICE_LOG_);
  if (!sheet) {
    sheet = book.insertSheet(DEVICE_LOG_);
    sheet.appendRow(DEVICE_HEADER_);
  }
  const all = rows_(sheet, DEVICE_HEADER_, 50000);
  const rows = all.filter(row => row[7] === device);
  const votes = rows.filter(row => row[1] === "vote");
  const reveals = rows.filter(row => row[1] === "reveal");
  return {sheet, all, votes, reveals};
}

function status_(votes, spent) {
  return {votes, spent, credits: Math.floor(votes / REVEAL_COST_) - spent, cost: REVEAL_COST_};
}

function handle_(book, roster, device, request, now) {
  if (request.action === "standings") {
    return {standings: roster.slice().sort((a, b) => (b.overall ?? -1) - (a.overall ?? -1))
      .map(p => ({name: p.name, pool: p.pool, mean: p.overall === null ? null : Math.round(p.overall)}))};
  }
  if (request.action === "teams") return teams_(roster);

  const log = journal_(book, device);
  const status = status_(log.votes.length, log.reveals.length);
  if (request.action === "start") {
    // Recover an already-paid result after an interrupted connection.
    const last = log.reveals[log.reveals.length - 1];
    return {status, lastReveal: last ? {player: last[4], skill: last[3], tier: last[6]} : null,
      skills: SKILLS_, players: roster.map(p => p.name), prompts: prompts_(book).map(p => p.skill)};
  }
  if (request.action === "reveal") {
    const player = roster.find(p => p.name === request.player);
    const index = SKILLS_.indexOf(request.skill);
    if (!player || index < 0) return {error: "invalid"};
    // The sequence is a precondition, never a client-supplied balance.
    if (request.spent !== status.spent) return {error: "stale"};
    if (status.credits < 1) return {error: "locked"};
    const pool = roster.filter(p => p.pool === player.pool);
    const ahead = pool.filter(p => p.ratings[index] > player.ratings[index]).length;
    const tier = 6 - Math.ceil((ahead + 1) * 5 / pool.length);
    log.sheet.appendRow([now, "reveal", Utilities.getUuid(), request.skill, player.name, "", tier, device]);
    return {tier, status: status_(status.votes, status.spent + 1)};
  }

  // The page picks the matchup, so check everything about it here.
  const {id, skill, choice} = request;
  if (typeof id !== "string" || !/^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/.test(id) ||
      !["Player A", "Player B", "About equal"].includes(choice)) return {error: "invalid"};
  const a = roster.find(p => p.name === request.a), b = roster.find(p => p.name === request.b);
  if (!a || !b || a === b) return {error: "invalid"};
  if (SKILLS_.includes(skill)) {
    if (a.pool !== b.pool) return {error: "invalid"};
  } else {
    const prompt = prompts_(book).find(p => p.skill === skill);
    if (!prompt || (prompt.rookies && !(a.rookie && b.rookie))) return {error: "invalid"};
  }
  // A retry after a lost response succeeds without adding a row. A repeated
  // pair succeeds too, but each device rates and earns credit for it once.
  const existing = log.all.find(row => row[2] === id);
  if (existing) return existing[7] === device ? {status} : {error: "invalid"};
  const key = pairKey_(skill, a.name, b.name);
  if (log.votes.some(row => pairKey_(row[3], row[4], row[5]) === key)) return {status};
  const last = log.votes[log.votes.length - 1];
  if (last && now - last[0] < 1000) return {error: "busy"};
  log.sheet.appendRow([now, "vote", id, skill, a.name, b.name, choice, device]);
  return {status: status_(status.votes + 1, status.spent)};
}

function pairKey_(skill, a, b) {
  return JSON.stringify([skill, ...[a, b].sort()]);
}

function prompts_(book) {
  const sheet = book.getSheetByName("Prompts");
  if (!sheet) return [];
  const names = new Set(SKILLS_);
  return rows_(sheet, ["Category", "Question", "Rookies"], 60).map(([skill, question, rookies]) => {
    if (typeof skill !== "string" || !/^[\p{L}\p{N}][^\r\n]{0,79}$/u.test(skill) ||
        typeof question !== "string" || !question || question.length > 200 ||
        typeof rookies !== "boolean" || names.has(skill)) {
      throw new Error("Invalid prompt");
    }
    names.add(skill);
    return {skill, rookies};
  });
}

// Fixed attendance comes from the organizer. Voters cannot request
// arbitrary subsets. Return alphabetized names without scores or ranks.
function teams_(roster) {
  const attending = roster.filter(p => p.attending);
  if (attending.length !== 30) return {error: "attendance"};
  const teams = Array.from({length: 5}, () => []);
  const sum = team => team.reduce((n, p) => n + (p.overall ?? 1000), 0);
  attending.sort((a, b) => (b.overall ?? 1000) - (a.overall ?? 1000)).forEach(player => {
    const next = teams.filter(t => t.length < 6).sort((a, b) => sum(a) - sum(b))[0];
    next.push(player);
  });
  const target = sum(attending) / 5;
  const women = attending.filter(p => p.pool === "Women").length / 5;
  function cost(team) {
    const missing = ["S", "MB", "L"].filter(tag => !team.some(p => p.tags.includes(tag))).length;
    return ((sum(team) - target) / 100) ** 2 + 10 * missing +
      2 * (team.filter(p => p.pool === "Women").length - women) ** 2;
  }
  for (let pass = 0; pass < 4; pass++) {
    for (let i = 0; i < 5; i++) for (let j = i + 1; j < 5; j++) {
      const a = teams[i], b = teams[j];
      for (let m = 0; m < 6; m++) for (let n = 0; n < 6; n++) {
        const before = cost(a) + cost(b);
        [a[m], b[n]] = [b[n], a[m]];
        if (cost(a) + cost(b) >= before) [a[m], b[n]] = [b[n], a[m]];
      }
    }
  }
  return {teams: teams.map(team => team.map(p => p.name).sort()).sort((a,b) => a[0].localeCompare(b[0]))};
}
