// The only public entry points are doGet and league. Keep every helper private.
const SKILLS_ = ["Serving", "Passing", "Setting", "Hitting", "Blocking", "Digging", "Communication", "Energy"];
const ROSTER_HEADER_ = ["Player", "Pool", "In", "Roles", "Rookie", ...SKILLS_];
const LOG_HEADER_ = ["Time (ms)", "Type", "Request", "Skill", "Player A", "Player B", "Result"];
const REVEAL_COST_ = 200;
const DEAL_TTL_ = 15 * 60 * 1000;

function doGet() {
  return HtmlService.createHtmlOutputFromFile("LeagueUI")
    .setTitle("Raider Rater").addMetaTag("viewport", "width=device-width, initial-scale=1");
}

function league(code, request) {
  let lock;
  try {
    if (typeof code !== "string" || !/^[a-f0-9]{64}$/.test(code) ||
        !request || typeof request.action !== "string") return {error: "denied"};
    const properties = PropertiesService.getScriptProperties();
    const digest = Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, code)
      .map(byte => ("0" + (byte & 255).toString(16)).slice(-2)).join("");
    const grant = properties.getProperty("invite_" + digest);
    if (!grant) return {error: "denied"};
    const member = JSON.parse(grant);
    if (typeof member.id !== "string" || !/^[a-z0-9]{12}$/.test(member.id) ||
        (member.role === "member" && !member.player) ||
        !["member", "organizer"].includes(member.role)) return {error: "denied"};
    if (request.action === "standings" && member.role !== "organizer") return {error: "denied"};

    lock = LockService.getScriptLock();
    if (!lock.tryLock(5000)) return {error: "busy"};
    const book = SpreadsheetApp.openById(properties.getProperty("LEAGUE_BOOK_ID"));
    const roster = roster_(book);
    if (member.player && !roster.some(p => p.name === member.player)) return {error: "denied"};
    const result = handle_(book, properties, roster, member, request, Date.now());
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

// One private, append-only journal per invite ID. A single row is the
// source of truth for a vote or a debit, including after a lost response.
function journal_(book, id) {
  const name = "Log_" + id;
  let sheet = book.getSheetByName(name);
  if (!sheet) {
    sheet = book.insertSheet(name);
    sheet.appendRow(LOG_HEADER_);
  }
  const rows = rows_(sheet, LOG_HEADER_, 20000);
  const votes = rows.filter(row => row[1] === "vote");
  const reveals = rows.filter(row => row[1] === "reveal");
  return {sheet, votes, spent: reveals.length, last: reveals[reveals.length - 1]};
}

function handle_(book, properties, roster, member, request, now) {
  const action = request.action;
  if (action === "standings") {
    if (member.role !== "organizer") return {error: "denied"};
    return {standings: roster.slice().sort((a, b) => (b.overall ?? -1) - (a.overall ?? -1))
      .map(p => ({name: p.name, pool: p.pool, mean: p.overall === null ? null : Math.round(p.overall)}))};
  }
  if (action === "teams") return teams_(roster);
  if (!["start", "deal", "skip", "vote", "reveal"].includes(action)) return {error: "invalid"};

  const log = journal_(book, member.id);
  const status = {
    votes: log.votes.length,
    spent: log.spent,
    credits: Math.floor(log.votes.length / REVEAL_COST_) - log.spent
  };
  if (action === "start") {
    // Recover an already-paid result after an interrupted connection.
    const last = log.last;
    const lastReveal = last ? {player: last[4], skill: last[3], tier: last[6]} : null;
    return {status, lastReveal, organizer: member.role === "organizer", skills: SKILLS_,
      players: roster.map(p => p.name)};
  }
  if (action === "reveal") {
    const player = roster.find(p => p.name === request.player);
    const index = SKILLS_.indexOf(request.skill);
    if (!player || index < 0) return {error: "invalid"};
    // The sequence is a precondition, never a client-supplied balance.
    if (request.spent !== log.spent) return {error: "stale"};
    if (status.credits < 1) return {error: "locked"};
    const pool = roster.filter(p => p.pool === player.pool);
    const ahead = pool.filter(p => p.ratings[index] > player.ratings[index]).length;
    const tier = 6 - Math.ceil((ahead + 1) * 5 / pool.length);
    log.sheet.appendRow([now, "reveal", Utilities.getUuid(), request.skill, player.name, "", tier]);
    return {tier, status: {...status, spent: status.spent + 1, credits: status.credits - 1}};
  }

  const key = "pending_" + member.id;
  const pending = JSON.parse(properties.getProperty(key) || "null");
  const used = pending && log.votes.some(row => row[2] === pending.id);
  const valid = pending && !used && pending.expires > now &&
    [pending.a, pending.b].every(name => roster.some(p => p.name === name &&
      name !== member.player && (!pending.pool || p.pool === pending.pool) &&
      (!pending.rookies || p.rookie)));
  if (action === "vote") {
    if (!valid || pending.id !== request.id) return {error: "stale"};
    if (!["Player A", "Player B", "About equal"].includes(request.choice)) return {error: "invalid"};
    const last = log.votes[log.votes.length - 1];
    if (last && now - last[0] < 1000) return {error: "busy"};
    // Read the matchup exclusively from server state. The next deal
    // detects this consumed ID even if the response never arrives.
    log.sheet.appendRow([now, "vote", pending.id, pending.skill,
      pending.a, pending.b, request.choice]);
    return {status: {...status, votes: status.votes + 1,
      credits: Math.floor((status.votes + 1) / REVEAL_COST_) - status.spent}};
  }
  if (action === "skip") {
    if (!valid || pending.id !== request.id) return {error: "stale"};
    if (now - pending.created < 1000) return {error: "busy"};
  }
  let deal = pending;
  if (!valid || action === "skip") {
    const pair = choose_(book, roster.filter(p => p.name !== member.player), log.votes, valid ? pending : null);
    if (!pair) return {error: "empty"};
    deal = {...pair, id: Utilities.getUuid(), created: now, expires: now + DEAL_TTL_};
    properties.setProperty(key, JSON.stringify(deal));
  }
  return {status, deal: {id: deal.id, question: deal.question, a: deal.a, b: deal.b}};
}

function pairKey_(skill, a, b) {
  return JSON.stringify([skill, ...[a, b].sort()]);
}

function choose_(book, players, votes, previous) {
  const seen = new Set(votes.map(row => pairKey_(row[3], row[4], row[5])));
  const avoid = previous && pairKey_(previous.skill, previous.a, previous.b);
  const questions = SKILLS_.map((skill, i) => ({skill, i, question: "Who’s better at " + skill + "?"}));
  const extras = book.getSheetByName("Prompts");
  if (extras) {
    for (const [skill, question, rookies] of rows_(extras, ["Category", "Question", "Rookies"], 60)) {
      if (typeof skill !== "string" || !/^[\p{L}\p{N}][^\r\n]{0,79}$/u.test(skill) ||
          typeof question !== "string" || !question || question.length > 200 ||
          typeof rookies !== "boolean" || questions.some(q => q.skill === skill)) {
        throw new Error("Invalid prompt");
      }
      questions.push({skill, question, rookies});
    }
  }
  // Weighted reservoir sampling favors close matchups, with a floor
  // so every unseen pair remains eligible. Never sort the ballot by Elo.
  const samples = [{pick: null, total: 0}, {pick: null, total: 0}];
  for (const q of questions) {
    const skill = q.i !== undefined;
    for (let i = 0; i < players.length; i++) {
      for (let j = i + 1; j < players.length; j++) {
        const a = players[i], b = players[j];
        if (skill && a.pool !== b.pool) continue;
        if (q.rookies && (!a.rookie || !b.rookie)) continue;
        const key = pairKey_(q.skill, a.name, b.name);
        if (key === avoid || seen.has(key)) continue;
        const p = skill ? 1 / (1 + 10 ** ((a.ratings[q.i] - b.ratings[q.i]) / 400)) : 0.5;
        const weight = 0.1 + 0.9 * 4 * p * (1 - p);
        const sample = samples[skill ? 0 : 1];
        sample.total += weight;
        if (Math.random() * sample.total < weight) {
          const [left, right] = Math.random() < 0.5 ? [a, b] : [b, a];
          sample.pick = {skill: q.skill, question: q.question, a: left.name, b: right.name,
            pool: skill ? a.pool : "", rookies: Boolean(q.rookies)};
        }
      }
    }
  }
  const [skills, prompts] = samples;
  if (prompts.pick && (!skills.pick || Math.random() < 0.25)) return prompts.pick;
  return skills.pick;
}

// Fixed attendance comes from the organizer. Members cannot request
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
