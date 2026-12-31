# League server

This Apps Script web app stores votes, tracks reveal credits, balances teams and returns organizer standings. The public voting page is its only client. No deploy hook, production spreadsheet ID, player ratings or credentials are included.

Nobody signs in to vote. Each browser makes a random token on first use and the server stores a short hash of it beside each vote. Clearing site data or changing phones starts again from zero. Votes are not tied to a name, so one person can vote from several devices, as with the Google Form. A script could also create tokens and submit votes. Each device rates a pair once and at most one pair per second.

## Set up a private test

1. Create an empty Google Sheet for testing. Keep its contents and editor access private. Set up a tab named `Roster` with these exact column headers, in order.

   ```text
   Player | Pool | In | Roles | Rookie | Serving | Passing | Setting | Hitting | Blocking | Digging | Communication | Energy
   ```

   Use separate columns. Enter unique names, `Men` or `Women`, real checkboxes for `In` and `Rookie`, and comma-separated tags from `S,MB,L` or a blank Roles cell. Leave unrated skills blank. Use numbers from 0 to 4000 for rated skills. Overall averages only rated skills. The dealer and tier calculation use 1000 for missing skills, and team balancing uses 1000 for an unrated player. Start with fictional data. Mark 30 players in for five teams of six. All roster members are eligible for skill comparisons regardless of attendance.

   Names and pools must match `POOLS` in `index.html`. Votes for anyone else are rejected.

2. Add a `Prompts` tab containing `Category`, `Question` and `Rookies` to accept superlatives. Use exact category names from the Python engine’s `SUPERLATIVES` list, which match `index.html`. Check the box for `Rookie of the Year` and match the roster flags to the engine’s `ROOKIES`. The page only deals superlatives listed here.

3. In a private, standalone Apps Script project with the V8 runtime, add `League.gs`. Under Project Settings, add the [script property](https://developers.google.com/apps-script/guides/properties) `LEAGUE_BOOK_ID` with the test spreadsheet ID. Use a dedicated owner account with access to only the required files. Script editors are trusted administrators.

4. Generate a link for each organizer in a private terminal. It prints a credential, so keep the output out of the repo and issue tracker.

   ```sh
   node tools/create-organizer-link.cjs
   ```

   Copy the property name and value into Script Properties and send the link privately. Opening it once saves organizer access on that device and shows everyone’s ratings under **Organizer standings**. Anyone with the link has the same access. Delete the property to revoke it. Organizer properties from the earlier invite version still work with `#organizer=<code>` added to the voting page address.

5. Follow Google's [web app deployment guide](https://developers.google.com/apps-script/guides/web). Execute as the owner. Access must be **Anyone** for the voting page to reach it. To update an existing deployment, edit it and choose a new version so its URL stays the same.

6. In a local copy, set `LEAGUE_URL` in `index.html` to the `/exec` URL and run `python3 tests/check.py --write`. Vote from two browsers. Check that each vote creates one row in `Log_devices`, undo creates none, and only the organizer link shows standings.

## Connect the ranking sync before cutover

The app creates one private `Log_devices` tab with eight fields.

| Field | Meaning |
| --- | --- |
| Time (ms) | Server time in Unix milliseconds |
| Type | `vote` or `reveal` |
| Request | Unique event ID |
| Skill | Skill name or optional category |
| Player A | First candidate or reveal subject |
| Player B | Second candidate or blank for reveals |
| Result | `Player A`, `Player B`, `About equal`, or a purchased tier |
| Device | Short hash of the browser’s random token |

Follow the [organizer’s sync guide](../sync/README.md) before enabling voting. The Python importer mirrors votes and reveal purchases, then refreshes the eight private rating columns. Credits start at zero. They never transfer from device counters or old invites. Keep journals append-only. `Log_<id>` tabs from the invite version are still imported. Use a fresh test book if you previously tried the draft with a `Time` column containing spreadsheet dates.

The server caps the roster at 100 players, optional prompts at 60 and the journal at 50,000 entries. It serializes operations with a [script lock](https://developers.google.com/apps-script/reference/lock/lock-service) and reads the whole journal per vote. Test concurrent use and [Apps Script quotas](https://developers.google.com/apps-script/guides/services/quotas) before rollout. For a larger league, move transactions and rate limiting to a dedicated service.

## Offline checks

Run from the repo root with Node and the same browser setup as the main README.

```sh
node --test tests/league.cjs
CHROME=/path/to/chromium node tests/rewards-browser.cjs
```

These run the real server code and voting page with an in-memory workbook. They cannot verify Google's deployment permissions, quotas or the organizer's external sync.
