# Existing ratings sync — reference for PR #2 adaptation

Sanitized copies of the current production sync scripts, shared so PR #2
(Apps Script backend) can be adapted to the existing setup. All Google
Form/Sheet/question IDs are replaced with `REDACTED_ID`. No ratings data,
credentials, or invite codes are included.

## How the current system works

- `sync_head_to_head.py` — the Elo engine. Pulls head-to-head matchup
  responses from a Google Form, appends new ones to the `Matchups` tab of a
  private rankings spreadsheet (deduped by response ID, edits update in
  place), and recomputes Elo rankings on the Men/Women tabs plus
  superlative Elo on the Superlatives tab. Also mirrors Rating Reveal
  spends and match scores, checks roster/pool membership against the league
  sheet, and prints ANOMALY tripwires for possible bad-faith voting.
- `sync_form_responses.py` — syncs 1–5 skill ratings from a second Google
  Form into that spreadsheet's `Form Responses` tab.
- `robustness_sim.py` — offline simulation used to tune Elo parameters.

Both scripts talk to Google via a local CLI wrapper (`gws`) using the
organizer's own account; they run on a daily schedule. There is no existing
Apps Script — the "existing system" is these Python scripts plus the
private spreadsheet.

## What adaptation needs to answer

1. Can the PR #2 backend's vote journal feed `sync_head_to_head.py`'s
   matchup ingestion (same fields: category, winner, loser, voter name
   optional, timestamp, dedupe ID), replacing the Google Form source?
2. Rating Reveals: currently mirrored from a separate form; PR #2 awards
   reveals server-side — the sync's reveal tabging should reconcile.
3. Cutover: stop counting legacy form submissions at an agreed time to
   avoid double counting (already in PR #2 checklist).
