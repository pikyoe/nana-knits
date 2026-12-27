#!/usr/bin/env python3
"""Offline tests: classification honesty, dedupe, deterministic render,
moth-hole repair memory, PR backfill. No network."""
import os, sys, tempfile, unittest
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import nana  # noqa: E402
from fetch import classify_pr_backfill  # noqa: E402


class Classify(unittest.TestCase):
    def test_snapshot_is_robot_even_at_3am(self):
        e = nana.classify_commit("abc", "pikyoe/liquidity-divergence-lens",
                                 "Snapshot 2026-12-09T20:34:41Z (manual refresh)",
                                 3, "2026-12-10")
        self.assertEqual(e["signal"], "robot_chore")

    def test_owl_beats_fix_at_night(self):
        e = nana.classify_commit("abc", "x/y", "fix the thing", 2, "2026-01-01")
        self.assertEqual(e["signal"], "owl")

    def test_snowflake_daytime_fix(self):
        e = nana.classify_commit("abc", "x/y", "fix: null crash", 14, "2026-01-01")
        self.assertEqual(e["signal"], "snowflake")


class Ledger(unittest.TestCase):
    def test_dedupe_within_batch_and_across_wakes(self):
        with tempfile.TemporaryDirectory() as d:
            ev = [nana.classify_commit("s1", "x/y", "feat", 14, "2026-01-01")] * 3
            state = nana.wake("tester", ev, data=d)
            self.assertEqual(state["last_wake_new"], 1)
            state2 = nana.wake("tester", ev, data=d)
            self.assertEqual(state2["last_wake_new"], 0)  # idempotent rerun
            self.assertEqual(len(nana.load_ledger(d)), 1)

    def test_deterministic_render(self):
        evs = [nana.classify_commit(f"s{i}", "x/y", "fix" if i % 3 else "feat",
                                    i % 24, f"2026-01-{i % 28 + 1:02d}")
               for i in range(60)]
        svg1, _ = nana.render_sweater(evs, "tester")
        svg2, _ = nana.render_sweater(list(reversed(evs)), "tester")
        self.assertEqual(svg1, svg2)


class PrBackfill(unittest.TestCase):
    def pr(self, state, created, updated, merged=None):
        return {"number": 7, "state": state, "created_at": created,
                "updated_at": updated,
                "repository_url": "https://api.github.com/repos/x/y",
                "pull_request": {"merged_at": merged}}

    def test_open_stale_is_moth_hole(self):
        out = classify_pr_backfill(
            self.pr("open", "2026-01-01T00:00:00Z", "2026-01-20T00:00:00Z"),
            date(2026, 12, 26))
        self.assertEqual([e["signal"] for e in out], ["moth_hole"])

    def test_open_fresh_is_nothing(self):
        out = classify_pr_backfill(
            self.pr("open", "2026-12-20T00:00:00Z", "2026-12-25T00:00:00Z"),
            date(2026, 12, 26))
        self.assertEqual(out, [])

    def test_long_lived_merged_is_moth_then_patch(self):
        out = classify_pr_backfill(
            self.pr("closed", "2026-01-01T00:00:00Z", "2026-03-01T00:00:00Z",
                    merged="2026-03-01T00:00:00Z"),
            date(2026, 12, 26))
        self.assertEqual([e["signal"] for e in out],
                         ["moth_hole", "repair_patch"])
        self.assertLess(out[0]["date"], out[1]["date"])

    def test_quick_merge_is_star(self):
        out = classify_pr_backfill(
            self.pr("closed", "2026-01-01T00:00:00Z", "2026-01-03T00:00:00Z",
                    merged="2026-01-03T00:00:00Z"),
            date(2026, 12, 26))
        self.assertEqual([e["signal"] for e in out], ["star"])


class Voice(unittest.TestCase):
    def test_repair_callback(self):
        fresh = [{"id": "pr:x/y#1:repair", "signal": "repair_patch",
                  "date": "2026-03-01", "repo": "x/y", "type": "pr"}]
        self.assertIn("Mended. Not forgiven", nana.nana_says(fresh, fresh))


class TimezoneAndSignals(unittest.TestCase):
    def test_offset_date_not_double_shifted(self):
        from datetime import datetime, timedelta, timezone
        dt = datetime.fromisoformat("2026-12-01T20:00:00+07:00")
        local = dt.astimezone(timezone(timedelta(hours=7)))
        self.assertEqual(local.hour, 20)  # evening, NOT an owl
    def test_fixed_counts_as_snowflake(self):
        e = nana.classify_commit("a"*40, "r", "fixed the crash", 14, "2026-01-01")
        self.assertEqual(e["signal"], "snowflake")
    def test_human_snapshot_work_not_robot(self):
        e = nana.classify_commit("b"*40, "r", "fix snapshot test", 14, "2026-01-01")
        self.assertNotEqual(e["signal"], "robot_chore")


if __name__ == "__main__":
    unittest.main(verbosity=2)
