#!/usr/bin/env python3
"""Sync head-to-head form responses and compute Elo rankings.

Form: Raiders Season 7 — Head-to-Head Ratings
Spreadsheet: Raiders Season 7 — Head-to-Head Rankings
Reads head-to-head matchups via the Forms API, appends any not yet in the
'Matchups' tab (deduped by response ID), and recomputes Elo per skill per
pool (start 1000, K=32). Only same-pool matchups change Elo; cross-pool
matchups are listed in Matchups but excluded from the rankings. A tie
counts as 0.5 each. Overall is the mean of a player's skill Elos that
have at least one matchup. Ranking tabs are rewritten in full each run,
sorted by Overall descending. The roster is monitored from the Closed
League Raiders sheet ('Season 7 Schedule' tab, numbered rows only — EXT
and sub rows are not roster players); pool membership itself persists in
this sheet's own Men/Women/Nonbinary tabs. New league players with no
pool yet, and rated players who left the league roster, are reported each
run for Jeremy to assign or remove.
"""
import json
import subprocess
import sys
from collections import Counter

FORM_ID = "REDACTED_ID"
SPREADSHEET_ID = "REDACTED_ID"
# Closed League Raiders — the league's own sheet; 'Season 7 Schedule' tab
# holds the roster (numbered rows 1-44 in column A, names in column B).
LEAGUE_SHEET_ID = "REDACTED_ID"

# League-roster players Jeremy deliberately left out of the ratings
# (removed Dec 8, 2026) — don't flag them as new players each run.
KNOWN_EXCLUDED = {"Nicole", "Audrey", "Jade"}

# Responses that must never sync (deleted test ratings, etc.).
SKIP_IDS = {
    # Test matchup deleted Dec 8, 2026 (anonymous Serving: George beat Ryan).
    "REDACTED_ID",
    # Background-submit test deleted Dec 8, 2026 (same matchup, via formResponse POST).
    "REDACTED_ID",
    # Jeremy's 8 dealer test matchups, deleted Dec 8, 2026 (all submitted 10:43 AM PT).
    "REDACTED_ID",
    "REDACTED_ID",
    "REDACTED_ID",
    "REDACTED_ID",
    "REDACTED_ID",
    "REDACTED_ID",
    "REDACTED_ID",
    "REDACTED_ID",
    # Jeremy's 3 dealer test matchups, deleted Dec 8, 2026 (submitted 10:56 AM PT).
    "REDACTED_ID",
    "REDACTED_ID",
    "REDACTED_ID",
}

# questionId -> column
QMAP = {
    "0fb443b7": "Rater",
    "70b28eed": "Skill",
    "66ced9db": "Player A",
    "6a370371": "Player B",
    "7904a16f": "Winner",
}
COLS = ["Response ID", "Timestamp", "Rater", "Skill", "Player A",
        "Player B", "Winner", "Winner Name"]
SKILLS = ["Serving", "Passing", "Setting", "Hitting", "Blocking",
          "Digging", "Communication", "Energy"]
# Renamed skills: old name -> current name, so stray rows submitted under
# the old name still count toward the renamed skill.
SKILL_ALIASES = {"Vibes": "Energy", "Chemistry": "Energy"}

# CLR Superlatives (from the 'CLR Superlatives' doc, Dec 2026): fun
# head-to-head categories dealt mixed into the rating tool. Votes land in
# Matchups under these names but are excluded from skill Elo and Overall;
# they get their own Elo per category over the combined pool, written to
# the Superlatives tab. Names must match the form's Skill dropdown options
# and the dealer's category list exactly.
SUPERLATIVES = [
    "Best Scorekeeper", "Best Commentator", "Best on-court fits",
    "Best off-court fits", "Most Polite", "HIT ME!", "Rookie of the Year",
    "Most Improved", "Kit-man/woman/person", "Hype Man/Woman/Person",
    "Most likely to eat the most pizza", "Floppiest Fish",
    "Goes for every ball", "Deepdish", "Flapjack Finesse",
    "Chose the Wrong Sport", "I GO I GO", "Pick-me hitter",
    "Notice me Senpai", "Best Smile", "Best Hair", "Im going to rat",
    "Into the Bleachers", "They Look Like Fun (drugs)",
    "They Look Like Fun (crime)", "Shake my hand", "Im the captain now",
    "Love Language: Physical Touch", "CEO Material", "Town drunk",
    "Dairy King/Queen", "Blademaster", "Best Man/Woman",
    "Hand of midas", "You've got a friend in me",
    "It's giving, cunt (respectfully)", "Most Moist",
]
# Rookie of the Year is restricted to these players (per the doc).
ROOKIES = {"Jared", "Tung", "Monique", "Andy"}

# Rating Reveals (quartile reveals earned per 200 ratings) are logged
# by the dealer to this form; the sync mirrors them into the
# 'Rating Reveals' tab and reports new ones.
INFO_FORM_ID = "REDACTED_ID"
INFO_QMAP = {
    "3d7f7aa2": "Rater",
    "3c0670b7": "Player",
    "41c62503": "Skill",
    "44aef3e8": "Tier",
}
INFO_COLS = ["Response ID", "Timestamp", "Rater", "Player", "Skill", "Tier"]

# Match scores (first to 21) reported from the Matchmaker; mirrored
# into the 'Match Scores' tab. Data only — does not affect Elo.
SCORE_FORM_ID = "REDACTED_ID"
SCORE_QMAP = {
    "4ab23e1c": "Session date",
    "650f99e7": "Round",
    "4e79ccf7": "Team A",
    "48ecc3bb": "Team B",
    "368aad88": "Score A",
    "26c118e2": "Score B",
    "23ca07c3": "Team A roster",
    "4c463e06": "Team B roster",
    "45a5ac2e": "Reporter",
}
SCORE_COLS = ["Response ID", "Timestamp"] + list(SCORE_QMAP.values())
POOLS = ["Men", "Women"]
K = 32
START = 1000

LEGEND = ("Elo starts at 1000 (K=32). Overall = average of skill Elos with "
          "at least one matchup. Only same-pool matchups count; cross-pool "
          "matchups are listed in Matchups but don't change Elo. "
          "A tie counts as half a win each.")


def gws(args):
    r = subprocess.run(["/opt/hatch/bin/hatch_gws_cli"] + args,
                       capture_output=True, text=True)
    if r.returncode != 0:
        print("gws failed:", r.stderr[:500], file=sys.stderr)
        sys.exit(1)
    return json.loads(r.stdout)


def list_responses(form_id=FORM_ID, since=None):
    """List form responses, optionally only those after `since`
    (RFC3339). Fetching only recent responses keeps each hourly run
    to a handful of Forms API requests instead of ~100 (the full
    history), which was exhausting the connector daily limit."""
    out, token = [], None
    while True:
        params = {"formId": form_id, "pageSize": 100}
        if since:
            params["filter"] = f"timestamp > {since}"
        if token:
            params["pageToken"] = token
        d = gws(["forms", "forms", "responses", "list",
                 "--params", json.dumps(params)])
        out.extend(d.get("responses", []))
        token = d.get("nextPageToken")
        if not token:
            return out


def since_from_timestamps(timestamps, overlap_hours=3):
    """Watermark for incremental fetch: newest synced timestamp minus
    an overlap window (covers late/edited responses). None if empty."""
    ts = [t for t in timestamps if t]
    if not ts:
        return None
    from datetime import datetime, timedelta, timezone
    newest = max(ts)
    try:
        dt = datetime.fromisoformat(newest.replace("Z", "+00:00"))
    except ValueError:
        return None
    dt = dt - timedelta(hours=overlap_hours)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def values_get(range_):
    d = gws(["sheets", "spreadsheets", "values", "get",
             "--params", json.dumps({"spreadsheetId": SPREADSHEET_ID,
                                     "range": range_})])
    return d.get("values", [])


def values_update(range_, values):
    gws(["sheets", "spreadsheets", "values", "update",
         "--params", json.dumps({"spreadsheetId": SPREADSHEET_ID,
                                 "range": range_,
                                 "valueInputOption": "USER_ENTERED"}),
         "--json", json.dumps({"range": range_, "majorDimension": "ROWS",
                               "values": values})])


def values_clear(range_):
    gws(["sheets", "spreadsheets", "values", "clear",
         "--params", json.dumps({"spreadsheetId": SPREADSHEET_ID,
                                 "range": range_})])


def answer_text(resp, qid):
    ans = resp.get("answers", {}).get(qid)
    if not ans:
        return ""
    vals = ans.get("textAnswers", {}).get("answers", [])
    return vals[0].get("value", "") if vals else ""


def winner_name(row):
    w = row["Winner"]
    if w == "Player A":
        return row["Player A"]
    if w == "Player B":
        return row["Player B"]
    if w == "About equal":
        return "Tie"
    return ""


def read_league_roster():
    """Player names from the Closed League Raiders 'Season 7 Schedule'
    tab. Roster rows are the numbered ones (column A is 1-44); the EXT /
    sub rows below them (column A blank or 'EXT') are not roster players."""
    d = gws(["sheets", "spreadsheets", "values", "get",
             "--params", json.dumps({"spreadsheetId": LEAGUE_SHEET_ID,
                                     "range": "'Season 7 Schedule'!A:B"})])
    roster = []
    for row in d.get("values", []):
        if len(row) >= 2 and row[0].strip().isdigit() and row[1].strip():
            roster.append(row[1].strip())
    return roster


def read_pools():
    """Current pool membership, from this sheet's own ranking tabs
    (column B). Pools persist here across runs; the league sheet is only
    monitored for roster changes, not read as the pool source."""
    pools = {}
    for pool in POOLS:
        rows = values_get(f"{pool}!B2:B")
        pools[pool] = [r[0].strip() for r in rows if r and r[0].strip()]
    return pools


def compute_elo(matchups, pools):
    """matchups: list of dicts sorted by timestamp. Returns
    {pool: {player: {skill: elo}}}, {pool: {player: matchup_count}}."""
    pool_of = {}
    for pool, players in pools.items():
        for p in players:
            pool_of[p] = pool
    elo = {pool: {p: {s: START for s in SKILLS} for p in players}
           for pool, players in pools.items()}
    played = {pool: {p: {s: 0 for s in SKILLS} for p in players}
              for pool, players in pools.items()}
    counts = {pool: {p: 0 for p in players} for pool, players in pools.items()}
    for m in matchups:
        a, b, skill = m["Player A"], m["Player B"], m["Skill"]
        skill = SKILL_ALIASES.get(skill, skill)
        if skill not in SKILLS or a not in pool_of or b not in pool_of:
            continue
        if pool_of[a] != pool_of[b]:
            continue
        pool = pool_of[a]
        ea, eb = elo[pool][a][skill], elo[pool][b][skill]
        exp_a = 1.0 / (1.0 + 10 ** ((eb - ea) / 400.0))
        exp_b = 1.0 - exp_a
        if m["Winner"] == "Player A":
            sa, sb = 1.0, 0.0
        elif m["Winner"] == "Player B":
            sa, sb = 0.0, 1.0
        else:  # About equal
            sa, sb = 0.5, 0.5
        elo[pool][a][skill] = ea + K * (sa - exp_a)
        elo[pool][b][skill] = eb + K * (sb - exp_b)
        played[pool][a][skill] += 1
        played[pool][b][skill] += 1
        counts[pool][a] += 1
        counts[pool][b] += 1
    return elo, played, counts


def overall_by_player(elo, played, pools):
    overall = {}
    for pool, players in pools.items():
        for p in players:
            vals = [elo[pool][p][s] for s in SKILLS if played[pool][p][s] > 0]
            overall[p] = sum(vals) / len(vals) if vals else None
    return overall


def anomaly_warnings(old_overall, new_overall, fresh):
    """Tripwires for bad-faith voting, checked against the rows added or
    edited in this sync. Thresholds calibrated on honest history: the
    heaviest honest day (265 matchups, Dec 9 2026) moved a player at
    most 22 Overall with at most 8% appearance share, while a simulated
    40-pick targeted attack moved its target +46. Flags mean 'worth a
    look', not proof — every vote is an auditable Matchups row and Elo
    recomputes from scratch, so bad rows can simply be removed."""
    warnings = []
    if not fresh:
        return warnings
    for p, new_val in new_overall.items():
        old_val = old_overall.get(p)
        if old_val is not None and new_val is not None \
                and abs(new_val - old_val) > 30:
            warnings.append(
                f"{p} Overall moved {old_val:.0f} -> {new_val:.0f} "
                f"({new_val - old_val:+.0f}) in one sync")
    if len(fresh) >= 30:
        appears = Counter()
        for m in fresh:
            appears[m["Player A"]] += 1
            appears[m["Player B"]] += 1
        player, n = appears.most_common(1)[0]
        if n / len(fresh) > 0.30:
            warnings.append(
                f"{player} appears in {n} of {len(fresh)} new/changed "
                f"matchups ({n / len(fresh):.0%})")
    repeats = Counter((m["Skill"], m["Player A"], m["Player B"], m["Winner"])
                      for m in fresh)
    (skill, a, b, winner), n = repeats.most_common(1)[0]
    if n >= 5:
        warnings.append(
            f"identical matchup submitted {n} times: {skill}, "
            f"{a} vs {b}, winner {winner}")
    decisive = [m for m in fresh if m["Winner Name"]]
    if len(decisive) >= 20:
        winner, n = Counter(m["Winner Name"] for m in decisive).most_common(1)[0]
        if n / len(decisive) > 0.5:
            warnings.append(
                f"{winner} won {n} of {len(decisive)} new/changed "
                f"decisive matchups ({n / len(decisive):.0%})")
    return warnings


def write_rankings(pools, elo, played, counts):
    header = ["#", "Player"] + SKILLS + ["Overall", "Matchups"]
    for pool in POOLS:
        players = pools[pool]
        rows = []
        for p in players:
            skill_elos = [elo[pool][p][s] for s in SKILLS
                          if played[pool][p][s] > 0]
            overall = (sum(skill_elos) / len(skill_elos)) if skill_elos else None
            rows.append((p, overall, counts[pool][p]))
        rows.sort(key=lambda r: (r[1] is None, -(r[1] or 0)))
        values = [header]
        for i, (p, overall, n) in enumerate(rows, start=1):
            vals = [i, p]
            for s in SKILLS:
                vals.append(round(elo[pool][p][s]) if played[pool][p][s] > 0 else "")
            vals.append(round(overall) if overall is not None else "")
            vals.append(n)
            values.append(vals)
        values.append([LEGEND])
        values_clear(f"{pool}!A1:P1000")
        values_update(f"{pool}!A1:P{len(values)}", values)


def compute_superlatives(matchups, pools):
    """Elo per superlative category over the combined pool (all players),
    kept separate from skill Elo/Overall. Rookie of the Year only counts
    matchups between eligible rookies."""
    players = [p for pool in POOLS for p in pools[pool]]
    elo = {c: {p: START for p in players} for c in SUPERLATIVES}
    played = {c: {p: 0 for p in players} for c in SUPERLATIVES}
    total = 0
    for m in matchups:
        cat, a, b = m["Skill"], m["Player A"], m["Player B"]
        if cat not in elo or a not in elo[cat] or b not in elo[cat]:
            continue
        if cat == "Rookie of the Year" and (a not in ROOKIES or b not in ROOKIES):
            continue
        ea, eb = elo[cat][a], elo[cat][b]
        exp_a = 1.0 / (1.0 + 10 ** ((eb - ea) / 400.0))
        if m["Winner"] == "Player A":
            sa = 1.0
        elif m["Winner"] == "Player B":
            sa = 0.0
        else:
            sa = 0.5
        elo[cat][a] = ea + K * (sa - exp_a)
        elo[cat][b] = eb + K * ((1 - sa) - (1 - exp_a))
        played[cat][a] += 1
        played[cat][b] += 1
        total += 1
    return elo, played, total


def ensure_tab(title):
    meta = gws(["sheets", "spreadsheets", "get",
                "--params", json.dumps({"spreadsheetId": SPREADSHEET_ID})])
    titles = [s["properties"]["title"] for s in meta["sheets"]]
    if title not in titles:
        gws(["sheets", "spreadsheets", "batchUpdate",
             "--params", json.dumps({"spreadsheetId": SPREADSHEET_ID}),
             "--json", json.dumps({"requests": [
                 {"addSheet": {"properties": {"title": title}}}]})])
        return True
    return False


def ensure_rows(title, needed):
    meta = gws(["sheets", "spreadsheets", "get",
                "--params", json.dumps({"spreadsheetId": SPREADSHEET_ID})])
    for sh in meta["sheets"]:
        props = sh["properties"]
        if props["title"] == title:
            rows = props.get("gridProperties", {}).get("rowCount", 0)
            if rows < needed:
                gws(["sheets", "spreadsheets", "batchUpdate",
                     "--params", json.dumps({"spreadsheetId": SPREADSHEET_ID}),
                     "--json", json.dumps({"requests": [{
                         "appendDimension": {
                             "sheetId": props["sheetId"],
                             "dimension": "ROWS",
                             "length": needed - rows}}]})])
            return


def write_superlatives(elo, played):
    ensure_tab("Superlatives")
    values = [["CLR Superlatives — Elo per category, separate from skill "
               "ratings and Overall."],
              ["Category", "#", "Player", "Elo", "Matchups"]]
    for cat in SUPERLATIVES:
        ranked = sorted((p for p in elo[cat] if played[cat][p] > 0),
                        key=lambda p: -elo[cat][p])
        if not ranked:
            values.append([cat, "", "(no votes yet)", "", 0])
        for i, p in enumerate(ranked, 1):
            values.append([cat, i, p, round(elo[cat][p]), played[cat][p]])
    ensure_rows("Superlatives", max(len(values), 5000))
    values_clear("Superlatives!A1:E5000")
    for i in range(0, len(values), 200):
        chunk = values[i:i + 200]
        values_update(f"Superlatives!A{i + 1}:E{i + len(chunk)}", chunk)


def sync_info_requests():
    """Mirror Rating Reveal reveals into the 'Rating Reveals' tab.
    Returns the list of newly synced rows (dicts)."""
    created = ensure_tab("Rating Reveals")
    if created:
        values_update("Rating Reveals!A1:F1", [INFO_COLS])
    seen_rows = values_get("Rating Reveals!A2:B")
    seen = {row[0] for row in seen_rows if row}
    since = since_from_timestamps(
        [row[1] for row in seen_rows if len(row) > 1])
    new = []
    for resp in list_responses(INFO_FORM_ID, since=since):
        rid = resp.get("responseId")
        if not rid or rid in seen:
            continue
        row = {c: "" for c in INFO_COLS}
        row["Response ID"] = rid
        row["Timestamp"] = resp.get("createTime", "")
        for qid, col in INFO_QMAP.items():
            row[col] = answer_text(resp, qid)
        new.append(row)
    if new:
        gws(["sheets", "spreadsheets", "values", "append",
             "--params", json.dumps({"spreadsheetId": SPREADSHEET_ID,
                                     "range": "Rating Reveals!A:F",
                                     "valueInputOption": "USER_ENTERED",
                                     "insertDataOption": "INSERT_ROWS"}),
             "--json", json.dumps({"range": "Rating Reveals!A:F",
                                   "majorDimension": "ROWS",
                                   "values": [[r[c] for c in INFO_COLS]
                                              for r in new]})])
    return new


def sync_scores():
    """Mirror Matchmaker score reports into the 'Match Scores' tab."""
    created = ensure_tab("Match Scores")
    if created:
        values_update("Match Scores!A1:K1", [SCORE_COLS])
    seen_rows = values_get("Match Scores!A2:B")
    seen = {row[0] for row in seen_rows if row}
    since = since_from_timestamps(
        [row[1] for row in seen_rows if len(row) > 1])
    new = []
    for resp in list_responses(SCORE_FORM_ID, since=since):
        rid = resp.get("responseId")
        if not rid or rid in seen:
            continue
        row = {c: "" for c in SCORE_COLS}
        row["Response ID"] = rid
        row["Timestamp"] = resp.get("createTime", "")
        for qid, col in SCORE_QMAP.items():
            row[col] = answer_text(resp, qid)
        new.append(row)
    if new:
        gws(["sheets", "spreadsheets", "values", "append",
             "--params", json.dumps({"spreadsheetId": SPREADSHEET_ID,
                                     "range": "Match Scores!A:K",
                                     "valueInputOption": "USER_ENTERED",
                                     "insertDataOption": "INSERT_ROWS"}),
             "--json", json.dumps({"range": "Match Scores!A:K",
                                   "majorDimension": "ROWS",
                                   "values": [[r[c] for c in SCORE_COLS]
                                              for r in new]})])
    return new


def main():
    since = since_from_timestamps(
        [row[1] for row in values_get("Matchups!B2:B") if len(row) > 1])
    responses = list_responses(since=since)
    seen = {}
    for i, row in enumerate(values_get("Matchups!A2:H")):
        if row:
            seen[row[0]] = (i + 2, row)
    pools = read_pools()
    old_matchups = [dict(zip(COLS, (row + [""] * len(COLS))[:len(COLS)]))
                    for _, row in sorted(seen.values())]
    old_matchups.sort(key=lambda m: m["Timestamp"])
    old_elo, old_played, _ = compute_elo(old_matchups, pools)
    old_overall = overall_by_player(old_elo, old_played, pools)
    new_rows, changed = [], []
    for resp in responses:
        rid = resp.get("responseId")
        if not rid or rid in SKIP_IDS:
            continue
        row = {c: "" for c in COLS}
        row["Response ID"] = rid
        row["Timestamp"] = resp.get("createTime", "")
        for qid, col in QMAP.items():
            row[col] = answer_text(resp, qid)
        row["Skill"] = SKILL_ALIASES.get(row["Skill"], row["Skill"])
        row["Winner Name"] = winner_name(row)
        values = [row[c] for c in COLS]
        if rid not in seen:
            new_rows.append(values)
        else:
            rn, old = seen[rid]
            old = (old + [""] * len(COLS))[:len(COLS)]
            if values != old:
                changed.append((rn, values))
    for i in range(0, len(new_rows), 100):
        gws(["sheets", "spreadsheets", "values", "append",
             "--params", json.dumps({"spreadsheetId": SPREADSHEET_ID,
                                     "range": "Matchups!A:H",
                                     "valueInputOption": "USER_ENTERED",
                                     "insertDataOption": "INSERT_ROWS"}),
             "--json", json.dumps({"range": "Matchups!A:H",
                                   "majorDimension": "ROWS",
                                   "values": new_rows[i:i + 100]})])
    for rn, values in changed:
        values_update(f"Matchups!A{rn}:H{rn}", [values])
    # Recompute Elo from all synced matchups, oldest first.
    all_rows = values_get("Matchups!A2:H")
    matchups = []
    for row in all_rows:
        if not row:
            continue
        row = (row + [""] * len(COLS))[:len(COLS)]
        matchups.append(dict(zip(COLS, row)))
    matchups.sort(key=lambda m: m["Timestamp"])
    roster = read_league_roster()
    in_pools = {p for players in pools.values() for p in players}
    new_players = [p for p in roster
                   if p not in in_pools and p not in KNOWN_EXCLUDED]
    gone_players = [p for p in sorted(in_pools) if p not in roster]
    elo, played, counts = compute_elo(matchups, pools)
    write_rankings(pools, elo, played, counts)
    sup_elo, sup_played, sup_total = compute_superlatives(matchups, pools)
    write_superlatives(sup_elo, sup_played)
    print(f"Synced {len(new_rows)} new matchup(s), updated {len(changed)} edited matchup(s); {len(matchups)} total matchups ({sup_total} superlative).")
    # Public counter sheet (anyone-with-link, count only) so the dealer can
    # show "ratings made during your session" factoids.
    try:
        from datetime import datetime, timezone
        subprocess.run(
            ["/opt/hatch/bin/hatch_gws_cli", "sheets", "spreadsheets",
             "values", "update",
             "--params", json.dumps(
                 {"spreadsheetId": "REDACTED_ID",
                  "range": "Sheet1!A1:B1", "valueInputOption": "RAW"}),
             "--json", json.dumps(
                 {"values": [[len(matchups),
                               datetime.now(timezone.utc).isoformat()]]})],
            capture_output=True, text=True, timeout=60)
    except Exception as e:
        print(f"counter update failed (non-fatal): {e}", file=sys.stderr)
    fresh = [dict(zip(COLS, v)) for v in new_rows] + \
            [dict(zip(COLS, v)) for _, v in changed]
    new_overall = overall_by_player(elo, played, pools)
    for warning in anomaly_warnings(old_overall, new_overall, fresh):
        print(f"ANOMALY (worth a look): {warning}")
    print(f"Roster check (Closed League Raiders): {len(roster)} players on the league roster, {len(in_pools)} in the ratings.")
    if new_players:
        print(f"NEW on the league roster, no pool yet (not dealt until assigned): {', '.join(new_players)}")
    if gone_players:
        print(f"In the ratings but no longer on the league roster (kept for now): {', '.join(gone_players)}")
    for r in sync_scores():
        print(f"MATCH SCORE: {r['Session date']} R{r['Round']} "
              f"{r['Team A']} {r['Score A']}-{r['Score B']} {r['Team B']}")
    for r in sync_info_requests():
        who = r["Rater"] or "anonymous"
        print(f"RATING REVEAL: {who} asked about {r['Player']}'s {r['Skill']} "
              f"— revealed {r['Tier']}")


if __name__ == "__main__":
    main()
