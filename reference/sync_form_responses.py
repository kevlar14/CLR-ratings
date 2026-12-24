#!/usr/bin/env python3
"""Sync Google Form responses into the Raiders rating sheet.

Form: Raiders Season 7 — Player Ratings
Spreadsheet: Raiders Season 7 — Player Ratings
Reads form responses via the Forms API, appends any not yet in the
'Form Responses' tab (deduped by response ID), and each row carries an
Overall formula so the pool tabs' Form Avg columns update automatically.
Edited responses (same response ID, changed answers) overwrite their
existing row in place, so a revision replaces the old rating instead of
double-counting in the average.
"""
import json
import subprocess
import sys

FORM_ID = "REDACTED_ID"
SPREADSHEET_ID = "REDACTED_ID"

# Responses that must never sync (deleted test ratings, etc.).
SKIP_IDS = {
    # Test response deleted Dec 8, 2026 (anonymous Charley rating).
    "REDACTED_ID",
}

# questionId -> (column, kind)
QMAP = {
    "344912f9": ("Rater", "text"),
    "7269cdce": ("Player", "text"),
    "756a0355": ("Serving", "scale"),
    "2cacea75": ("Passing", "scale"),
    "536bec1c": ("Setting", "scale"),
    "1b9421ea": ("Hitting", "scale"),
    "7dffc251": ("Blocking", "scale"),
    "0d5ad1c9": ("Digging", "scale"),
    "6d27074c": ("Communication", "scale"),
    "7c12affc": ("Energy", "scale"),
    "4bfcb43f": ("Notes", "text"),
}
COLS = ["Response ID", "Timestamp", "Rater", "Player", "Serving", "Passing",
        "Setting", "Hitting", "Blocking", "Digging",
        "Communication", "Energy", "Notes", "Overall"]


def gws(args):
    r = subprocess.run(["/opt/hatch/bin/hatch_gws_cli"] + args,
                       capture_output=True, text=True)
    if r.returncode != 0:
        print("gws failed:", r.stderr[:500], file=sys.stderr)
        sys.exit(1)
    return json.loads(r.stdout)


def list_responses():
    out, token = [], None
    while True:
        params = {"formId": FORM_ID, "pageSize": 100}
        if token:
            params["pageToken"] = token
        d = gws(["forms", "forms", "responses", "list",
                 "--params", json.dumps(params)])
        out.extend(d.get("responses", []))
        token = d.get("nextPageToken")
        if not token:
            return out


def existing_rows():
    """responseId -> (sheet row number, stored values) for synced rows."""
    d = gws(["sheets", "+read", "--spreadsheet", SPREADSHEET_ID,
             "--range", "Form Responses!A2:N"])
    out = {}
    for i, row in enumerate(d.get("values", [])):
        if row:
            out[row[0]] = (i + 2, row)
    return out


def answer_text(resp, qid):
    ans = resp.get("answers", {}).get(qid)
    if not ans:
        return ""
    vals = ans.get("textAnswers", {}).get("answers", [])
    return vals[0].get("value", "") if vals else ""


def set_overall(row_num):
    formulas = [[f"=IFERROR(AVERAGE(E{row_num}:L{row_num}),\"\")"]]
    fbody = {"range": f"Form Responses!N{row_num}",
             "majorDimension": "ROWS", "values": formulas}
    fparams = {"spreadsheetId": SPREADSHEET_ID,
               "range": f"Form Responses!N{row_num}",
               "valueInputOption": "USER_ENTERED"}
    gws(["sheets", "spreadsheets", "values", "update",
         "--params", json.dumps(fparams), "--json", json.dumps(fbody)])


def main():
    responses = list_responses()
    seen = existing_rows()
    new_rows, changed = [], []
    for resp in responses:
        rid = resp.get("responseId")
        if not rid or rid in SKIP_IDS:
            continue
        row = {c: "" for c in COLS}
        row["Response ID"] = rid
        row["Timestamp"] = resp.get("createTime", "")
        for qid, (col, _kind) in QMAP.items():
            row[col] = answer_text(resp, qid)
        values = [row[c] for c in COLS[:-1]] + [""]  # Overall filled below
        if rid not in seen:
            new_rows.append(values)
        else:
            rn, old = seen[rid]
            old = (old + [""] * len(COLS))[:len(COLS)]
            if values[:-1] != old[:-1]:
                changed.append((rn, values))
    if not new_rows and not changed:
        print(f"No new responses ({len(responses)} total, {len(seen)} already synced).")
        return
    if new_rows:
        # Append rows, then set Overall formulas for the appended range.
        body = {"range": "Form Responses!A:N", "majorDimension": "ROWS",
                "values": new_rows}
        params = {"spreadsheetId": SPREADSHEET_ID, "range": "Form Responses!A:N",
                  "valueInputOption": "USER_ENTERED", "insertDataOption": "INSERT_ROWS"}
        d = gws(["sheets", "spreadsheets", "values", "append",
                 "--params", json.dumps(params), "--json", json.dumps(body)])
        updated = d.get("updates", {})
        rng = updated.get("updatedRange", "")
        # updatedRange looks like 'Form Responses'!A43:N45 — set Overall formulas there.
        import re
        m = re.search(r"!A(\d+):N(\d+)", rng)
        if m:
            start, end = int(m.group(1)), int(m.group(2))
            for r in range(start, end + 1):
                set_overall(r)
    for rn, values in changed:
        # Edited response: overwrite its row in place, then refresh Overall.
        body = {"range": f"Form Responses!A{rn}:N{rn}",
                "majorDimension": "ROWS", "values": [values]}
        params = {"spreadsheetId": SPREADSHEET_ID,
                  "range": f"Form Responses!A{rn}:N{rn}",
                  "valueInputOption": "USER_ENTERED"}
        gws(["sheets", "spreadsheets", "values", "update",
             "--params", json.dumps(params), "--json", json.dumps(body)])
        set_overall(rn)
    print(f"Synced {len(new_rows)} new response(s), updated {len(changed)} edited response(s).")


if __name__ == "__main__":
    main()
