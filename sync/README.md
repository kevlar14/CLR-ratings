# Connect the private Elo job

`sync_journal.py` is a new entry point for the organizer’s existing Python job. It imports the private `sync_head_to_head.py` module and calls its Elo, superlative, anomaly, roster and ranking functions. Keep both scripts and credentials outside the Pages checkout. The [sanitized reference](https://github.com/kevlar14/CLR-ratings/tree/71723f18db09365b9637f9375c6825ec0b368055/reference) is for offline tests only.

The default command previews changes. It reads the two private workbooks and the league roster, prints counts and flags anomalies. It never calls the matchup or reveal Forms, the public counter, or the old script’s `main()`. Keep the output private because warnings can name players.

## Test with fictional players

1. Follow the [pilot setup](../apps-script/README.md) with an owner-only deployment. Use an isolated copy of the Python module with its spreadsheet IDs pointing to private **test** files. Keep the organizer’s existing authenticated `gws` wrapper. Use Python 3.11 or newer.
2. In the test rankings file, set up `Men` and `Women` with names in column B from row 2. Use the same names and pools as the pilot’s `Roster`. Add `Matchups` and `Rating Reveals` with the headers below. Use a test league sheet with numbered rows and matching names in columns A and B of `Season 7 Schedule`.

   | Tab | Row 1, one header per cell |
   | --- | --- |
   | Matchups | Response ID, Timestamp, Rater, Skill, Player A, Player B, Winner, Winner Name |
   | Rating Reveals | Response ID, Timestamp, Rater, Player, Skill, Tier |

3. Copy only `sync_journal.py` beside the private test module. Set the test book ID to the same value used in Apps Script. Pick an explicit UTC boundary before the first test vote. The example date is for the rehearsal only.

   ```sh
   export LEAGUE_BOOK_ID='<test Apps Script workbook ID>'
   export CLR_CUTOVER_UTC='2026-01-01T00:00:00Z'
   python3 sync_journal.py
   ```

4. With empty histories, use an organizer invite to cast one decisive skill vote between two fictional players. Preview again. Expect one new vote. Verify every target is a test file, then run the commands below.

   ```sh
   python3 sync_journal.py --apply
   python3 sync_journal.py
   ```

   Expect one matchup, skill Elo of 1016 and 984, and zero new events on the second preview. Check the same ratings in `Roster!F:M` next to the correct names. The job owns these eight columns. It leaves attendance, roles and rookie flags alone. Test the app with multiple members and confirm the organizer view updates after sync.

## Switch the daily job

1. Back up both workbooks. Agree on a UTC cutover time. Disable the old matchup and reveal Forms, including edits, **before** that time. Pause the old daily job and run a final legacy sync. Verify all accepted submissions made it into the two history tabs. Preserve response IDs and timezone-qualified timestamps. Freeze these rows. Late Forms data is never fetched by the new job.
2. Prepare a fresh production pilot workbook and fresh grants. Keep access closed until cutover. Check the roster, pools, rookie flags and prompt names against the private engine. Set the production book ID and agreed timestamp in the scheduler’s private environment. Run the preview. A legacy timestamp at or after the boundary, a journal event before it, or an ID conflict stops the import. Resolve discrepancies against backups before continuing.
3. At or after cutover, run one `--apply` with no pilot votes yet. Verify the rankings still match the last legacy run. Check the initial private ratings before distributing invites. Redirect members to the new app. The public Pages buttons still target the old Forms until the site is switched separately.
4. Replace the head-to-head schedule with **one** non-overlapping writer. Run `python3 sync_journal.py --apply --sync-scores` to retain the existing match score Form sync. Omit `--sync-scores` to leave scores alone. Keep the independent 1–5 job unchanged. Keep the old matchup and reveal sync disabled. Do not edit or reorder the roster during a run.
5. Review counts, private anomaly warnings and quotas after each run. The job scans all journals. Ratings and tiers use the most recent successful sync. Confirm that the organizer’s wrapper supports Sheets `values batchGet` with multiple ranges and `UNFORMATTED_VALUE` during rehearsal.

## Reconciliation and recovery

- Each request UUID becomes `journal:<uuid>`. The winner is derived from the two names and choice. Ties and superlatives follow the existing engine. The rater column stays blank. Private journal tabs are still linkable to invites by administrators.
- A reveal mirrors the tier actually returned by Apps Script (1–5, 5 highest). Historical Form tiers stay unchanged. Only Apps Script debits credits. The importer never writes to the journals or recalculates past purchases.
- Reruns compare both history tabs with the journals before appending missing rows. Missing or changed sources halt the run. Keep revoked members’ logs. Investigate flagged rows privately before correcting any history.
- Writes across workbooks are separate. If a run fails, pause scheduling, check both books and preview again. The existing ranking writer clears and rewrites pool tabs. Restore missing pool membership from backup if interrupted there. Retry with the same cutover. For rollback, pause voting and preserve journals first. Reconcile accepted votes before reopening any legacy intake.

## Offline verification

From the repo root with Python 3.11+, Node and the pinned reference commit available locally, run

```sh
git fetch origin reference/existing-sync
python3 tests/test_journal.py -v
node --test tests/league.cjs
```

The Python test loads the reviewed reference commit from Git and substitutes in-memory Google calls. It exercises the real Apps Script dealer, 200 fictional votes, one earned reveal, the reference Elo functions, retries and cutover checks. It requires no Google account.
