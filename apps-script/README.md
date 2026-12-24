# Private league pilot

This is a separate Apps Script web app. The existing GitHub Pages and Google Forms flow stays live until the organizer chooses to switch. No deploy hook, production spreadsheet ID, player ratings or credentials are included.

The pilot handles skill and optional superlative ballots, personal reveal credits, team balancing and organizer standings. The existing private ranking sync remains responsible for updating Elo. Score reporting and manual lineup editing remain on the original pages.

## Set up a private test

1. Create an empty Google Sheet for testing. Keep its contents and editor access private. Set up a tab named `Roster` with these exact column headers, in order.

   ```text
   Player | Pool | In | Roles | Rookie | Serving | Passing | Setting | Hitting | Blocking | Digging | Communication | Energy
   ```

   Use separate columns. Enter unique names, `Men` or `Women`, real checkboxes for `In` and `Rookie`, and comma-separated tags from `S,MB,L` or a blank Roles cell. Leave unrated skills blank. Use numbers from 0 to 4000 for rated skills. Overall averages only rated skills. The dealer and tier calculation use 1000 for missing skills, and team balancing uses 1000 for an unrated player. Start with fictional data. Mark 30 players in for five teams of six. All roster members are eligible for skill comparisons regardless of attendance.

2. Optionally add a `Prompts` tab containing `Category`, `Question` and `Rookies`. Use exact category names from the Python engine’s `SUPERLATIVES` list. Check the box for `Rookie of the Year` and match the roster flags to the engine’s `ROOKIES`. Superlative matchups can cross pools. The dealer targets one prompt in four and otherwise prefers similarly rated players within each pool. It excludes a member's own player and previously rated pairs.

3. In a private, standalone Apps Script project with the V8 runtime, add `League.gs` and an HTML file named `LeagueUI` containing `LeagueUI.html`. Under Project Settings, add the [script property](https://developers.google.com/apps-script/guides/properties) `LEAGUE_BOOK_ID` with the test spreadsheet ID. Use a dedicated owner account with access to only the required files. Script editors are trusted administrators.

4. Generate one invite per person in a private terminal. These examples print credentials. Keep terminal logs, codes and property values out of the repo and issue tracker.

   ```sh
   node tools/create-invite.cjs member "Example Player"
   node tools/create-invite.cjs organizer
   ```

   Copy each printed property name and JSON value into Script Properties. Share only the matching private code with its intended holder. The player name must match the roster exactly. An organizer who plays should also supply their roster name. Anyone with a code can use its privileges. These ballots are pseudonymous and organizers can link activity to invite IDs. Removing the property revokes the code. For rotation, reuse the existing property value with a newly generated property name so the journal and credits remain intact. Avoid giving a person multiple IDs.

5. Follow Google's [web app deployment guide](https://developers.google.com/apps-script/guides/web). Start with access limited to the owner, execute as the owner and use a test deployment. Give the narrowest available Google audience access only after testing. Share the deployment URL separately from invite codes. Only the Apps Script page has the [Google RPC bridge](https://developers.google.com/apps-script/guides/html/communication).

6. Test two independent accounts. Check that organizer standings are inaccessible to members, a vote creates one journal row, undo creates none, and refreshing does not duplicate a ballot. Check the balancing output and test revocation. For the 200-vote threshold, use the automated fixture below.

## Connect the ranking sync before cutover

The app creates a private `Log_<id>` tab per invite ID. Each row has seven fields.

| Field | Meaning |
| --- | --- |
| Time (ms) | Server time in Unix milliseconds |
| Type | `vote` or `reveal` |
| Request | Unique event ID |
| Skill | Skill name or optional category |
| Player A | First candidate or reveal subject |
| Player B | Second candidate or blank for reveals |
| Result | `Player A`, `Player B`, `About equal`, or a purchased tier |

Follow the [organizer’s sync guide](../sync/README.md) before enabling voting. The Python importer mirrors votes and reveal purchases, then refreshes the eight private rating columns. Credits start at zero in a fresh book. They never transfer from device counters. Keep journals append-only, including after revocation. Use a fresh test book if you previously tried the draft with a `Time` column containing spreadsheet dates.

The pilot caps the roster at 100 players, optional prompts at 60 and each journal at 20,000 entries. It serializes operations with a [script lock](https://developers.google.com/apps-script/reference/lock/lock-service) and reads the current member's history per request. Test concurrent use and [Apps Script quotas](https://developers.google.com/apps-script/guides/services/quotas) before rollout. For a larger league, move transactions and rate limiting to a dedicated service.

## Offline checks

Run from the repo root with Node and the same browser setup as the main README.

```sh
node --test tests/league.cjs
CHROME=/path/to/chromium node tests/league-browser.cjs
```

These use an in-memory workbook, test grants and a local RPC bridge. They cannot verify Google's deployment permissions, quotas or the organizer's external sync.
