"""Run beside the organizer's private sync_head_to_head.py after a final Forms sync."""
import argparse
import json
import os
import re
from datetime import datetime, timedelta, timezone

import sync_head_to_head as engine


LOG = ["Time (ms)", "Type", "Request", "Skill", "Player A", "Player B", "Result"]
DEVICES = "Log_devices"
ROSTER = ["Player", "Pool", "In", "Roles", "Rookie", *engine.SKILLS]
PREFIX = "journal:"
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def whole_number(value):
    # Sheets stores numeric values as doubles, even for integer cells.
    return type(value) is int or (type(value) is float and value.is_integer())


def timestamp(text):
    instant = datetime.fromisoformat(text)
    if instant.tzinfo is None:
        raise ValueError("Timestamps must include a time zone")
    return instant.astimezone(timezone.utc)


def sheets(book, method, body=None, **params):
    args = ["sheets", "spreadsheets", *method.split(), "--params",
            json.dumps({"spreadsheetId": book, **params})]
    if body is not None:
        args.extend(["--json", json.dumps(body)])
    return engine.gws(args)


def strip_devices(log):
    """Validate the shared journal, then drop its Device column."""
    if not log or log[0] != [*LOG, "Device"] or len(log) > 50001:
        raise ValueError("Check device journal header and size")
    for line, cells in enumerate(log[1:], 2):
        if len(cells) != 8 or not re.fullmatch(r"d[0-9a-f]{11}", str(cells[7])):
            raise ValueError(f"Invalid device journal row {line}")
    return [cells[:7] for cells in log]


def read_book(book):
    meta = sheets(book, "get", fields="sheets(properties(title))")
    logs = sorted(s["properties"]["title"] for s in meta["sheets"]
                  if s["properties"]["title"].startswith("Log_"))
    if any(name != DEVICES and not re.fullmatch(r"Log_[a-z0-9]{12}", name) for name in logs):
        raise ValueError("Unexpected journal tab name")
    ranges = ["Roster!A:M", *(f"{name}!A:{'H' if name == DEVICES else 'G'}" for name in logs)]
    tables = []
    for i in range(0, len(ranges), 20):
        batch = ranges[i:i + 20]
        data = sheets(book, "values batchGet", ranges=batch,
                      valueRenderOption="UNFORMATTED_VALUE")
        for _, table in zip(batch, data["valueRanges"], strict=True):
            tables.append(table.get("values", []))
    roster, *journals = tables
    journals = [strip_devices(log) if name == DEVICES else log
                for name, log in zip(logs, journals, strict=True)]
    if not roster or roster[0] != ROSTER or not 1 <= len(roster) - 1 <= 100:
        raise ValueError("Check Roster header and player count")
    return roster[1:], journals


def validate_roster(roster, pools):
    players = {player: pool for pool, names in pools.items() for player in names}
    if len(players) != sum(map(len, pools.values())) or len(players) != len(roster):
        raise ValueError("Check pool sizes and duplicate players")
    seen = set()
    for row in roster:
        if (len(row) < 5 or not isinstance(row[0], str) or row[0] not in players
                or row[0].casefold() in seen or players[row[0]] != row[1]
                or not row[0] or not row[0][0].isalnum() or type(row[4]) is not bool):
            raise ValueError("Roster must match the ranking pools with unique names and rookie flags")
        seen.add(row[0].casefold())
    return players


def events(journals, roster, players, cutoff):
    rookies = {r[0] for r in roster if r[4]} & engine.ROOKIES
    votes, reveals = {}, {}
    for log in journals:
        if not log or log[0] != LOG or len(log) > 50001:
            raise ValueError("Check journal header and size")
        for line, cells in enumerate(log[1:], 2):
            if len(cells) != 7:
                raise ValueError(f"Incomplete journal row {line}")
            ms, kind, uid, skill, a, b, result = cells
            if (not whole_number(ms) or not 0 <= ms < 253402300800000
                    or not isinstance(uid, str)
                    or not re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", uid)
                    or a not in players):
                raise ValueError(f"Invalid journal identity, player or time at row {line}")
            when = EPOCH + timedelta(milliseconds=int(ms))
            if when < cutoff:
                raise ValueError("Pre-cutover journal entry found. Use a fresh production book")
            rid = PREFIX + uid
            row = {"Response ID": rid, "Timestamp": when.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
                   "Rater": "", "Skill": skill}
            if kind == "vote":
                if (a == b or b not in players or result not in ("Player A", "Player B", "About equal")
                        or (skill in engine.SKILLS and players[a] != players[b])
                        or (skill not in engine.SKILLS and skill not in engine.SUPERLATIVES)
                        or (skill == "Rookie of the Year" and not {a, b} <= rookies)):
                    raise ValueError(f"Invalid journal matchup at row {line}")
                row.update({"Player A": a, "Player B": b, "Winner": result})
                row["Winner Name"] = engine.winner_name(row)
                target = votes
            elif (kind == "reveal" and skill in engine.SKILLS and b == ""
                  and whole_number(result) and 1 <= result <= 5):
                row.update({"Player": a, "Tier": str(int(result))})
                target = reveals
            else:
                raise ValueError(f"Invalid journal event at row {line}")
            previous = votes.get(rid) or reveals.get(rid)
            if previous and previous != row:
                raise ValueError("Conflicting events share a request ID")
            target[rid] = row
    return votes, reveals


def reconcile(tab, end, columns, incoming, cutoff):
    """Keep the final Forms snapshot immutable. Check both sides before any writes."""
    rows = engine.values_get(f"{tab}!A1:{end}")
    if not rows or rows[0] != columns:
        raise ValueError(f"Check {tab} headers in the rankings workbook")
    existing = {}
    for line, cells in enumerate(rows[1:], 2):
        if not cells:
            continue
        row = dict(zip(columns, cells + [""] * len(columns)))
        rid = row["Response ID"]
        if not rid or rid in existing:
            raise ValueError(f"Missing or duplicate ID in {tab} row {line}")
        if rid.startswith(PREFIX):
            if incoming.get(rid) != row:
                raise ValueError(f"Changed or missing source for {tab} row {line}")
        elif timestamp(row["Timestamp"]) >= cutoff:
            raise ValueError(f"Legacy row at or after cutover in {tab} row {line}")
        existing[rid] = row
    fresh = [row for rid, row in incoming.items() if rid not in existing]
    fresh.sort(key=lambda r: (r["Timestamp"], r["Response ID"]))
    return list(existing.values()), fresh


def append(tab, end, columns, rows):
    area = f"{tab}!A:{end}"
    for i in range(0, len(rows), 100):
        values = [[row[c] for c in columns] for row in rows[i:i + 100]]
        sheets(engine.SPREADSHEET_ID, "values append", {"values": values},
               range=area, valueInputOption="RAW", insertDataOption="INSERT_ROWS")


def order(row):
    # Keep the original engine's stable timestamp sort for the entire Forms
    # history. Journal timestamps are fixed-width UTC with an ID tie-breaker.
    rid = row["Response ID"]
    journal = rid.startswith(PREFIX)
    return journal, row["Timestamp"], rid if journal else ""


def run(book, cutoff, *, apply=False, scores=False):
    if not book or book in (engine.SPREADSHEET_ID, engine.LEAGUE_SHEET_ID):
        raise ValueError("Set LEAGUE_BOOK_ID to the separate private Apps Script workbook")
    if apply and cutoff > datetime.now(timezone.utc):
        raise ValueError("Wait for cutover before applying")
    roster, logs = read_book(book)
    pools = engine.read_pools()
    players = validate_roster(roster, pools)
    votes, reveals = events(logs, roster, players, cutoff)
    old, fresh = reconcile("Matchups", "H", engine.COLS, votes, cutoff)
    _, spends = reconcile("Rating Reveals", "F", engine.INFO_COLS, reveals, cutoff)

    old.sort(key=order)
    before, prior_played, _ = engine.compute_elo(old, pools)
    matchups = sorted(old + fresh, key=order)
    elo, played, counts = engine.compute_elo(matchups, pools)
    sup_elo, sup_played, total = engine.compute_superlatives(matchups, pools)
    warnings = engine.anomaly_warnings(engine.overall_by_player(before, prior_played, pools),
                                       engine.overall_by_player(elo, played, pools), fresh)
    ratings = [[elo[pool][name][skill] if played[pool][name][skill] else ""
                for skill in engine.SKILLS] for name, pool, *_ in roster]
    league = set(engine.read_league_roster())
    print("APPLY" if apply else "PREVIEW", f"{len(logs)} journals, {len(fresh)} new votes, "
          f"{len(spends)} new reveals, {len(matchups)} total matchups ({total} superlatives)")
    for player in sorted(league - players.keys() - engine.KNOWN_EXCLUDED):
        print("New league player without a pool:", player)
    for player in sorted(players.keys() - league):
        print("Rated player missing from league roster:", player)
    for warning in warnings:
        print("ANOMALY (worth a look):", warning)
    if not apply:
        return

    append("Matchups", "H", engine.COLS, fresh)
    append("Rating Reveals", "F", engine.INFO_COLS, spends)
    engine.write_rankings(pools, elo, played, counts)
    engine.write_superlatives(sup_elo, sup_played)
    # Do not attach ratings to the wrong player if the organizer reordered rows.
    current = sheets(book, "values get", range="Roster!A2:B", valueRenderOption="UNFORMATTED_VALUE")
    if current.get("values") != [r[:2] for r in roster]:
        raise ValueError("Roster changed during sync. Recheck and rerun")
    sheets(book, "values update", {"values": ratings},
           range=f"Roster!F2:M{len(roster) + 1}", valueInputOption="RAW")
    if scores:
        print("New match scores:", len(engine.sync_scores()))
    print("Sync complete")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--apply", action="store_true", help="write updates after validation")
    parser.add_argument("--sync-scores", action="store_true", help="also run the existing score sync")
    args = parser.parse_args()
    if args.sync_scores and not args.apply:
        parser.error("--sync-scores requires --apply")
    try:
        run(os.environ["LEAGUE_BOOK_ID"], timestamp(os.environ["CLR_CUTOVER_UTC"]),
            apply=args.apply, scores=args.sync_scores)
    except (KeyError, ValueError) as exc:
        parser.error(str(exc))
