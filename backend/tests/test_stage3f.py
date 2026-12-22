import json
import unittest
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from backend import ors, stage3f
from backend.optimization_config import SearchConfig, VALIDATION_STRATEGIES
from backend.tests.test_efficiency import Clock
from backend.tests.test_optimizer import network


class ValidationTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.clock = Clock()
        for ctx in (patch.object(ors, "ROOT", self.root),
                    patch.object(ors, "api_key", return_value="private-token"),
                    patch.object(stage3f, "Limiter", self.clock.limiter),
                    redirect_stdout(StringIO()), redirect_stderr(StringIO())):
            self.enterContext(ctx)

    def cli(self, *args):
        with patch("sys.argv", ["stage3f", *args]):
            return stage3f.main()

    def test_design_and_dry_run(self):
        self.assertEqual(len(set(stage3f.experiments())), 18)
        self.assertEqual(stage3f.LIMIT, 60)
        self.assertEqual(dict(SearchConfig().allocations), VALIDATION_STRATEGIES["A"])
        with patch.object(ors, "post_json") as send:
            self.assertEqual(self.cli(), 0)
            send.assert_not_called()
        self.assertFalse(list(self.root.iterdir()))

    def test_full_mocked_suite_and_skip(self):
        with patch.object(ors, "post_json", side_effect=network) as send:
            self.assertEqual(self.cli("--live"), 0)
            self.assertEqual(send.call_count, 1080)
            self.assertEqual(self.cli("--live"), 0)
            self.assertEqual(send.call_count, 1080)
        files = list(self.root.rglob("result.json"))
        self.assertEqual(len(files), 18)
        summary = json.loads(next(self.root.rglob("summary.json")).read_text())
        self.assertEqual(len(summary["comparisons"]), 6)
        for file in files:
            result = json.loads(file.read_text())
            d = result["diagnostics"]
            self.assertEqual(d["requests"], 60)
            self.assertEqual(d["termination"], stage3f.BUDGET_STOP)
            for phase, fraction in result["allocations"].items():
                self.assertAlmostEqual(sum(d["requests_by_phase"][phase].values()),
                                       60 * fraction, delta=1)
            if result["method"] == "C":
                self.assertEqual(sum(d["attempts"].values()), 0)
            geo = json.loads(next(file.parent.glob("*.geojson")).read_text())
            self.assertEqual(geo["type"], "FeatureCollection")
            self.assertEqual(len(geo["features"]), 1 + 2*result["count"])
            self.assertTrue(all(len(r["geometry"]["coordinates"]) == 3
                                for r in geo["features"][2::2]))
            self.assertNotIn("private-token", file.read_text())

    def test_interrupted_arm_retains_calls_and_does_not_repeat(self):
        calls = []
        def fail(*args):
            calls.append(args)
            if len(calls) == 32:
                raise ValueError("service unavailable")
            return network(*args)
        args = ("--location", "berlin", "--seed", "42", "--strategy", "A", "--live")
        with patch.object(ors, "post_json", side_effect=fail):
            self.assertEqual(self.cli(*args), 1)
            self.assertEqual(self.cli(*args), 0)
        self.assertEqual(len(calls), 60)
        self.assertEqual(calls[0][0], ors.SNAP_URL)
        result = json.loads(next(self.root.rglob("result.json")).read_text())
        self.assertEqual(result["resumes"], 1)
        self.assertEqual(result["diagnostics"]["failed_requests"]["directions"], 1)
        self.assertTrue(result["complete"])

    def test_short_list_cannot_win(self):
        with patch.object(ors, "post_json", side_effect=network):
            self.cli("--live", "--location", "munich", "--seed", "123")
        rows = [json.loads(path.read_text()) for path in self.root.rglob("result.json")]
        rows[0].update(mean=0, count=1)
        self.assertEqual(stage3f.summarize(rows)["wins"], {"incomparable": 1})
        rows[0].update(count=5)
        self.assertEqual(stage3f.summarize(rows)["wins"], {rows[0]["method"]: 1})
        rows[0].update(complete=False)
        self.assertFalse(stage3f.summarize(rows)["comparisons"])

    def test_persistent_directions_error_skips_one_and_replays_offline(self):
        args = ("--location", "berlin", "--seed", "123", "--strategy", "C", "--live")
        sent = []
        def fail(*args):
            sent.append(args)
            if 6 <= len(sent) <= 8:
                raise ors.TransientError(500)
            if len(sent) == 10:
                raise ValueError("simulated interruption")
            return network(*args)
        with patch.object(ors, "post_json", side_effect=fail):
            self.assertEqual(self.cli(*args), 1)
            self.assertEqual(self.clock.now, 3)
            self.assertEqual(sent[5], sent[6])
            self.assertEqual(sent[6], sent[7])
            self.assertNotEqual(sent[7], sent[8])
            path = next(self.root.rglob("step-0006.json"))
            original = path.read_bytes()
            step = json.loads(original)
            self.assertIn("500", step["failure"])
            self.assertEqual(step["retries"]["directions"], 2)
            self.assertEqual(step["failures"]["directions"], 3)
            self.assertEqual(self.cli(*args), 0)
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(len(sent), 60)
            self.assertEqual(sent.count(sent[5]), 3)
        report = json.loads(next(self.root.rglob("result.json")).read_text())
        self.assertTrue(report["complete"])
        self.assertEqual(report["diagnostics"]["requests"], 60)
        self.assertEqual(report["diagnostics"]["failed_requests"]["directions"], 4)

    def test_directions_outage_pauses_and_snap_is_not_skippable(self):
        args = ("--location", "berlin", "--seed", "42", "--live")
        def outage(url, body, key):
            if url == ors.SNAP_URL:
                return network(url, body, key)
            raise ors.TransientError(500)
        with patch.object(ors, "post_json", side_effect=outage) as send:
            self.assertEqual(self.cli(*args), 1)
            self.assertEqual(send.call_count, 10)
        with patch.object(ors, "post_json", side_effect=ors.TransientError(500)) as send:
            self.assertEqual(self.cli("--location", "munich", "--live"), 1)
            self.assertEqual(send.call_count, 3)

    def test_last_call_500_does_not_exceed_cap(self):
        def fail(url, body, key):
            if send.call_count == 60:
                raise ors.TransientError(500)
            return network(url, body, key)
        with patch.object(ors, "post_json", side_effect=fail) as send:
            self.assertEqual(self.cli("--location", "berlin", "--seed", "42",
                                      "--strategy", "C", "--live"), 0)
            self.assertEqual(send.call_count, 60)

    def test_experimental_profile_is_opt_in_and_isolated(self):
        args = ("--location", "berlin", "--seed", "42", "--strategy", "A", "--live")
        with patch.object(ors, "post_json", side_effect=network) as send:
            self.assertEqual(self.cli(*args), 0)
            original = self.root / "stage3f-results/berlin/42/A/result.json"
            saved = original.read_bytes()
            self.assertEqual(self.cli(*args, "--refinement", "experimental"), 0)
            self.assertEqual(send.call_count, 120)
            self.assertEqual(original.read_bytes(), saved)
            experimental = self.root / "stage3f-experimental/berlin/42/A/result.json"
            self.assertEqual(json.loads(experimental.read_text())["refinement_profile"], "experimental")
            self.assertEqual(SearchConfig().operations["distance"], .35)
