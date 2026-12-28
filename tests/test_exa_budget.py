import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import textwrap
import unittest
from datetime import datetime

from pipeline.exa_budget import used_exa_today

ROOT = Path(__file__).resolve().parents[1]
NOW = "2026-12-10T14:40:00+00:00"
def sample(run_id, date, slot, queries, cost=0, raw=20):
    return {"id": run_id, "started_at": date, "stats": {"ci_slot": slot, "raw": raw},
            "cost": {"queries": queries, "total": cost}}

class ExaBudgetTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.path = self.root / "data" / "runs.jsonl"
        self.path.parent.mkdir()
        self.workflow = (ROOT / ".github/workflows/pipeline.yml").read_text()

    def tearDown(self):
        self.tmp.cleanup()

    def ledger(self, *rows):
        self.path.write_text("".join(json.dumps(row) + "\n" for row in rows))

    def gate(self, slot="am", event="schedule", now=NOW):
        # Exercise the actual GitHub Actions gate, without YAML or paid calls.
        script = self.workflow.split("python - <<'PY' >> \"$GITHUB_OUTPUT\"\n",1)[1].split("\n          PY",1)[0]
        script = textwrap.dedent(script).replace(
            "now = datetime.now(timezone.utc)",
            "now = datetime.fromisoformat(" + repr(now) + ")")
        schedule = "30 0-7 * * *" if slot == "am" else "30 12-18 * * *"
        out = subprocess.check_output([sys.executable, "-c", script], cwd=self.root,
            env={**os.environ, "PYTHONPATH": str(ROOT), "EVENT": event, "SCHEDULE": schedule}, text=True)
        return dict(line.split("=",1) for line in out.splitlines())

    def test_first_round_can_search(self):
        self.ledger()
        for slot in ("am","pm"):
            self.assertEqual(self.gate(slot)["no_exa"], "false")
            self.assertEqual(self.gate(slot)["run"], "true")

    def test_pm_first_am_delayed_is_free_only(self):
        self.ledger(sample("pm-first", "2026-12-10T03:26:00+00:00","pm",42,.294))
        self.assertEqual(self.gate("am")["run"], "true")
        self.assertEqual(self.gate("am")["no_exa"], "true")
        self.assertIn("pm-first", self.gate("am")["why"])

    def test_am_first_pm_is_free_only(self):
        self.ledger(sample("am-first","2026-12-10T03:26:00+00:00","am",42,.294))
        self.assertEqual(self.gate("pm")["run"], "true")
        self.assertEqual(self.gate("pm")["no_exa"], "true")
        self.assertEqual(self.gate("am")["run"], "false")

    def test_free_round_does_not_consume_exa(self):
        self.ledger(sample("free","2026-12-10T03:26:00+00:00","pm",0))
        self.assertEqual(self.gate("am")["no_exa"], "false")

    def test_failed_paid_channel_attempt_raw_zero_counts(self):
        self.ledger(sample("exa-failed","2026-12-10T03:26:00+00:00","pm",42,0,0))
        self.assertEqual(self.gate("am")["run"], "true")
        self.assertEqual(self.gate("am")["no_exa"], "true")
        self.assertEqual(self.gate("pm")["run"], "true")
        self.assertEqual(self.gate("pm")["no_exa"], "true")

    def test_manual_workflow_keeps_collection_not_exa(self):
        self.ledger(sample("already","2026-12-10T03:26:00+00:00","am",42,.294))
        self.assertEqual(self.gate("am","workflow_dispatch")["run"], "true")
        self.assertEqual(self.gate("am","workflow_dispatch")["no_exa"], "true")

    def test_day_resets_in_utc_and_ignores_malformed_record(self):
        self.ledger(sample("previous-day","2026-12-10T07:59:00+08:00","pm",42,.294))
        with self.path.open("a") as f:
            f.write("not-json\n")
        self.assertIsNone(used_exa_today(self.path, datetime.fromisoformat(NOW)))
        self.assertEqual(self.gate("am")["no_exa"], "false")

    def test_legacy_positive_cost_without_query_count(self):
        row = sample("legacy","2026-12-10T03:26:00+00:00","pm",42,.294)
        row["cost"].pop("queries")
        self.ledger(row)
        self.assertEqual(self.gate("am")["no_exa"], "true")

if __name__ == "__main__":
    unittest.main()
