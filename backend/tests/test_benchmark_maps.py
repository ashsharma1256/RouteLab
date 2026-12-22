import json
import unittest
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from backend import benchmark, ors
from backend.tests.test_optimizer import network
from backend.tests.test_efficiency import Clock


class BenchmarkMaps(unittest.TestCase):
    def test_munich_maps_and_numerical_output(self):
        args = "benchmark --locations munich --seeds 42 73 --live".split()
        output = StringIO()
        with (TemporaryDirectory() as root, patch.object(ors, "ROOT", Path(root)),
              patch.object(benchmark, "Limiter", return_value=Clock().limiter()),
              patch.object(ors, "api_key", return_value="test"),
              patch.object(ors, "post_json", side_effect=network) as post,
              patch("sys.argv", args), redirect_stdout(output), redirect_stderr(StringIO())):
            self.assertEqual(benchmark.main(), 0)
            lines = [json.loads(line) for line in output.getvalue().splitlines()]
            self.assertEqual(len(lines), 3)
            self.assertEqual(post.call_count, 80)
            for result in lines[1:]:
                for method, run in result["runs"].items():
                    name = f"seed-{result['seed']}-{method}.geojson"
                    path = Path(root) / "benchmark-maps" / "munich" / name
                    data = json.loads(path.read_text())
                    self.assertEqual(data["type"], "FeatureCollection")
                    features = data["features"]
                    self.assertEqual(features[0]["properties"]["kind"], "current_location")
                    routes = features[2::2]
                    self.assertEqual(len(routes), run["count"])
                    self.assertEqual([f["properties"]["candidate_id"] for f in routes],
                                     run["diagnostics"]["ranked_ids"])
                    for marker, route in zip(features[1::2], routes):
                        self.assertEqual(route["properties"]["strategy"], method)
                        self.assertEqual(route["geometry"]["type"], "LineString")
                        self.assertEqual(marker["geometry"]["coordinates"],
                                         route["geometry"]["coordinates"][0][:2])
