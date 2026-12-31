# Raider Rater

This repository publishes two static pages. The source, roster, pools, attendance, role tags and photos in `photos/` are public. Keep the ranking sheet, exports, credentials and any private photos outside this repository.

## Voting

Open `index.html` to vote. The dealer favors unseen pairs and skills with less coverage on this device. The browser remembers the count, seen matchups and players to omit. Picking your name is optional. It stays on the device, skips your own matchups and is never sent. Undo is available for about eight seconds.

By default the page sends votes to Google Forms. It cannot verify receipt, and progress counters are cosmetic. The private sync calculates ratings. Setting `LEAGUE_URL` in `index.html` switches votes to the league server below and turns on rating reveals.

## Balancing teams

Open `teams.html` to balance teams by role and pool. The existing public role tags are editable. They stay independent of any ratings file.

For skill balancing, an organizer can select **Load private ratings** on a trusted device and then **Re-roll teams**. The file stays in memory for the current page. Anyone viewing the screen can see the loaded ratings. Use **Clear ratings** or reload before handing off the device.

Use a private JSON object with one key per non-EXT roster name. Each value is an array of eight numbers in this order. The importer also accepts the sync's numbered skill entries with the rating first in each entry. It checks the whole file before applying changes. The maximum file size is 128 KiB.

| Index | Skill |
| --- | --- |
| 0 | Serving |
| 1 | Passing |
| 2 | Setting |
| 3 | Hitting |
| 4 | Blocking |
| 5 | Digging |
| 6 | Communication |
| 7 | Energy |

A single fictional row looks like this.

```json
{"Example Player": [1000, 1010, 980, 1020, 990, 1000, 1030, 970]}
```

The organizer view uses the rounded eight-skill mean minus 1000. **Copy teams** gives names and schedule. **Share teams** also includes attendance choices, drop-ins, manual overrides, tags, locks and pins. Anyone with the link can read these. Shared and saved rosters use alphabetical order within each team. The private file and its scores are excluded.

The new link format uses a new roster order. Old links and saved lineups use incompatible numeric IDs. Recreate lineups and issue fresh links. Name-based settings carry over. Changing player IDs, default role masks or baseline attendance requires versioning the share format and checking saved state compatibility.

## Publishing checklist

1. Stop any external job that commits ratings or old page templates. Keep future exports private. Sync only approved public roster changes here.
2. Confirm the public roster, roles, photos and attendance are approved for publication. Check sharing permissions on Google Forms, response sheets and the attendance sheet. Keep responses private.
3. Treat form submissions as untrusted. The private sync must validate player membership, matchup eligibility, winner choices, dates and scores, and handle text as literal data. Names and browser counters cannot establish identity. Enforce authentication, duplicate checks and rate limits at a trusted service before accepting votes when integrity matters. Retire the public form path when that service takes over.
4. Review older releases, cached pages, commits and PRs separately. Updating these files cannot recall published copies. Coordinate any [history cleanup](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository) with the owner.
5. Run the checks below before publishing. On a host with response header control, set `Content-Security-Policy: frame-ancestors 'none'` in the HTTP response. The Pages versions hide the UI when framed.

## Local checks

The pages use hashes for inline scripts. After reviewing script edits run `python3 tests/check.py --write` to refresh them. Run the check without the flag to verify the hashes and public roster structure.

```sh
python3 tests/check.py
npm install --no-save --package-lock=false --ignore-scripts playwright-core@1.66.1
CHROME=/path/to/chromium node tests/browser.cjs
```

The browser test uses synthetic private ratings and intercepts all browser requests. It does not send real votes, submit scores or read live sheets.

## League server and rating reveals

The [Apps Script server](apps-script/README.md) stores votes, counts them per device and returns an earned rating reveal after every 200. Voters need no code or account. A [Python importer](sync/README.md) connects its private workbook to the organizer’s existing Elo script. The server stays unused until `LEAGUE_URL` is set. `play.html` keeps old links working by opening the voting page.
