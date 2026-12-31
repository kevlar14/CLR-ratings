"""Exercise the actual reference engine, with all Google calls replaced in memory."""
import io
import json
import subprocess
import sys
import types
import unittest
from contextlib import redirect_stdout
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
REF = "71723f18db09365b9637f9375c6825ec0b368055:reference/sync_head_to_head.py"
source = subprocess.check_output(["git", "show", REF], cwd=ROOT)
engine = types.ModuleType("sync_head_to_head")
exec(compile(source, REF, "exec"), engine.__dict__)
sys.modules[engine.__name__] = engine
sys.path.insert(0, str(ROOT / "sync"))
import sync_journal as sync

START = sync.timestamp("1970-01-01T02:46:40Z")
LOG = "Log_aaaaaaaaaaaa"
A, B, C = "Person 1", "Person 2", "Person 16"
PAST = "1970-01-01T02:46:39.999Z"


def vote(n, result="Player A", skill="Serving", b=B):
    return [10000000 + n, "vote", f"00000000-0000-4000-8000-{n:012d}", skill, A, b, result]


class JournalTest(unittest.TestCase):
    def setUp(self):
        self.log = [sync.LOG, vote(0), vote(1, "About equal"), vote(2, "Player B", "Best Hair", C),
                    [10000003.0, "reveal", vote(3)[2], "Serving", A, "", 5.0]]
        self.roster = [sync.ROSTER, [B, "Men", True, "", True],
                       [C, "Women", False, "", False], [A, "Men", True, "", True]]
        self.data = {
            "Roster": self.roster, LOG: self.log,
            "Men": [["#", "Player"], [1, A], [2, B]],
            "Women": [["#", "Player"], [1, C]],
            "Season 7 Schedule": [[str(i), p] for i, p in enumerate([A, B, C], 1)],
            "Matchups": [engine.COLS, ["old", PAST, "", "Passing", A, B, "Player B", B]],
            "Rating Reveals": [engine.INFO_COLS, ["prior", PAST, "", B, "Serving", "4"]],
            "Superlatives": [],
        }
        self.writes = []
        self.enterContext(patch.object(engine, "gws", self.google))
        self.enterContext(patch.object(engine, "list_responses", side_effect=AssertionError("Forms")))
        self.enterContext(patch.object(engine, "ROOKIES", {A, B}))
        self.enterContext(patch.object(engine, "sync_scores", return_value=[]))
        self.out = self.enterContext(redirect_stdout(io.StringIO()))

    def google(self, args):
        self.assertEqual(args[:2], ["sheets", "spreadsheets"])
        params = json.loads(args[args.index("--params") + 1])
        book = params["spreadsheetId"]
        method = args[2:args.index("--params")]
        if method == ["get"]:
            return {"sheets": [{"properties": {"title": name, "gridProperties": {"rowCount": 5000}}}
                               for name in self.data]}
        if method == ["values", "batchGet"]:
            self.assertEqual(book, "pilot")
            self.assertEqual(params["valueRenderOption"], "UNFORMATTED_VALUE")
            return {"valueRanges": [{"values": deepcopy(self.data[r.split("!")[0]])}
                                    for r in params["ranges"]]}
        name, area = params["range"].split("!")
        name = name.strip("'")
        rows = self.data[name]
        if method == ["values", "get"]:
            if area == "B2:B":
                rows = [r[1:2] for r in rows[1:]]
            if area == "A2:B":
                rows = [r[:2] for r in rows[1:]]
            return {"values": deepcopy(rows)}
        self.writes.append((book, name, area))
        if method == ["values", "clear"]:
            rows.clear()
            return {}
        values = json.loads(args[args.index("--json") + 1])["values"]
        if method == ["values", "append"]:
            self.assertIn(name, ("Matchups", "Rating Reveals"))
            self.assertEqual(params["valueInputOption"], "RAW")
            rows.extend(values)
        elif method == ["values", "update"] and name == "Roster":
            self.assertEqual((book, area, params["valueInputOption"]), ("pilot", f"F2:M{len(rows)}", "RAW"))
            for r, skills in zip(rows[1:], values, strict=True):
                r[5:] = skills
        else:
            self.assertEqual(method, ["values", "update"])
            self.assertIn(name, ("Men", "Women", "Superlatives"))
            rows.extend(values)
        return {}

    def test_preview_and_cutover(self):
        sync.run("pilot", START)
        self.assertEqual(self.writes, [])
        self.assertIn("3 new votes, 1 new reveals", self.out.getvalue())
        sync.run("pilot", START, apply=True, scores=True)
        engine.sync_scores.assert_called_once_with()
        rows = self.data["Matchups"]
        self.assertEqual([row[-1] for row in rows[1:]], [B, A, "Tie", C])
        self.assertEqual(rows[2][0:3], ["journal:" + vote(0)[2], "1970-01-01T02:46:40.000Z", ""])
        self.assertEqual(self.data["Rating Reveals"][-1][2:], ["", A, "Serving", "5"])
        self.assertEqual(self.data["Superlatives"][0][0][:17], "CLR Superlatives ")
        self.assertIn(["Best Hair", 1, C, 1016, 1], self.data["Superlatives"])
        self.assertAlmostEqual(self.roster[3][5], 1016 + 32 * (0.5 - 1 / (1 + 10 ** (-32 / 400))))
        self.assertEqual(self.roster[1][6:], [1016] + [""] * 6)
        self.assertEqual(self.roster[2][5:], [""] * 8)
        before = deepcopy(self.data)
        sync.run("pilot", START, apply=True)
        self.assertEqual(before, self.data)
        self.assertIn("0 new votes, 0 new reveals", self.out.getvalue())

    def test_retry_after_interruption(self):
        with patch.object(engine, "write_rankings", side_effect=RuntimeError("interrupted")):
            with self.assertRaises(RuntimeError):
                sync.run("pilot", START, apply=True)
        sync.run("pilot", START, apply=True)
        self.assertEqual(len(self.data["Matchups"]), 5)
        self.assertEqual(len(self.data["Rating Reveals"]), 3)
        self.assertEqual(self.roster[3][6], 984)

    def test_reordered_roster_does_not_receive_incorrect_ratings(self):
        with patch.object(engine, "write_superlatives", side_effect=lambda *_: self.roster.reverse()):
            with self.assertRaisesRegex(ValueError, "Roster changed"):
                sync.run("pilot", START, apply=True)
        self.assertFalse(any(book == "pilot" for book, _, _ in self.writes))

    def test_final_forms_snapshot_alone_keeps_existing_elo(self):
        del self.data[LOG]
        sync.run("pilot", START, apply=True)
        self.assertEqual(self.roster[3][5:], ["", 984] + [""] * 6)
        self.assertEqual(self.roster[1][5:], ["", 1016] + [""] * 6)
        engine.sync_scores.assert_not_called()

    def test_order_dedupe_anomalies_and_reused_ids(self):
        self.data["Log_bbbbbbbbbbbb"] = [sync.LOG, vote(0), *[vote(i) for i in range(9, 3, -1)]]
        sync.run("pilot", START, apply=True)
        self.assertIn("ANOMALY", self.out.getvalue())
        self.assertEqual([r[0] for r in self.data["Matchups"][2:]],
                         ["journal:" + vote(i)[2] for i in range(10) if i != 3])
        self.writes.clear()
        self.log.append(vote(0, "Player B"))
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            sync.run("pilot", START, apply=True)
        self.assertFalse(self.writes)

    def test_overlap_or_changed_history_stops_before_writes(self):
        for name in ("Matchups", "Rating Reveals"):
            self.data[name][1][1] = "1970-01-01T03:46:40+01:00"
            with self.assertRaisesRegex(ValueError, "Legacy"):
                sync.run("pilot", START, apply=True)
            self.data[name][1][1] = PAST
        with self.assertRaisesRegex(ValueError, "Pre-cutover"):
            sync.run("pilot", sync.timestamp("1970-01-01T02:46:40.001Z"), apply=True)
        self.assertFalse(self.writes)
        sync.run("pilot", START, apply=True)
        self.writes.clear()
        self.log.pop()
        with self.assertRaisesRegex(ValueError, "missing source"):
            sync.run("pilot", START, apply=True)
        self.assertFalse(self.writes)

    def test_invalid_input(self):
        with self.assertRaises(ValueError):
            sync.timestamp("2026-12-20T00:00:00")
        for bad in [vote(1, "=bad"), vote(4, b=C), vote(4, b=A), vote(4, b="Absent"),
                    vote(4, skill="Other"), vote(4, skill="Rookie of the Year", b=C),
                    self.log[-1][:-1] + [6], [0]]:
            with self.subTest(bad=bad):
                self.log.append(bad)
                with self.assertRaises(ValueError):
                    sync.run("pilot", START, apply=True)
                self.log.pop()
        self.roster[1][1] = "Women"
        with self.assertRaises(ValueError):
            sync.run("pilot", START, apply=True)
        self.assertFalse(self.writes)

    def test_device_journal(self):
        header = [*sync.LOG, "Device"]
        self.data["Log_devices"] = [header, [*vote(9), "d0123456789a"]]
        sync.run("pilot", START)
        self.assertIn("2 journals, 4 new votes", self.out.getvalue())
        for bad in ([header, vote(9)], [header, [*vote(9), "123456789012"]], [sync.LOG, vote(9)]):
            self.data["Log_devices"] = bad
            with self.assertRaisesRegex(ValueError, "device journal"):
                sync.run("pilot", START, apply=True)
        self.assertFalse(self.writes)

    def test_apps_script_to_elo(self):
        # Take actual Apps Script output through the same API boundary.
        raw = subprocess.check_output(["node", "-e", """
            const {fixture,pick,logName} = require('./tests/league-fixture.cjs');
            const f = fixture();
            const {skills} = f.call("start");
            let n = 0;
            for (const skill of skills) for (let i=0; i<15; i++) for (let j=i+1; j<15 && n<200; j++, n++) {
              if (f.call("vote",pick({skill,a:"Person "+i,b:"Person "+j})).status?.votes !== n+1) throw Error("vote");
              f.advance(1001);
            }
            if (!f.call("reveal",{player:"Person 2",skill:"Passing",spent:0}).tier) throw Error("reveal");
            console.log(JSON.stringify([f.roster.rows, f.book.getSheetByName(logName).rows]));
        """], cwd=ROOT)
        roster, log = json.loads(raw)
        del self.data[LOG]
        self.data.update({"Roster": roster, "Log_devices": log})
        for pool in engine.POOLS:
            self.data[pool] = [["#", "Player"]] + [[1, r[0]] for r in roster[1:] if r[1] == pool]
        sync.run("pilot", START, apply=True)
        self.assertEqual(len(self.data["Matchups"]), 202)
        self.assertEqual(self.data["Rating Reveals"][-1][-1], str(log[-1][6]))
        self.assertEqual(sum(r[-1] for p in engine.POOLS for r in self.data[p][1:-1]), 402)


if __name__ == "__main__":
    unittest.main()
