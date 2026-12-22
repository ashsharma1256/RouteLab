import unittest
from unittest.mock import patch

from backend.loop import URL, build_request, extract_route, request_loop


class LoopTests(unittest.TestCase):
    @patch("backend.loop.requests.post")
    def test_request(self, post):
        payload = build_request(8.7, 49.4, 12.5, 7)
        self.assertEqual(payload["coordinates"], [[8.7, 49.4]])
        self.assertEqual(payload["options"]["round_trip"]["length"], 12500)
        request_loop(payload, "test")
        post.assert_called_once_with(
            URL, headers={"Authorization": "test"}, json=payload, timeout=(5, 60), allow_redirects=False
        )

    def test_extraction(self):
        coords = [[8, 49, 10], [8.01, 49, 15], [8, 49, 10]]
        props = {"summary": {"distance": 1460, "duration": 250}}
        feature = {"geometry": {"type": "LineString", "coordinates": coords},
                   "properties": props}
        data = {"features": [feature]}
        self.assertIsNone(extract_route(data)["properties"]["ascent_m"])
        props.update(ascent=5, descent=5, extras={"surface": {"values": [[0, 2, 3]]}})
        route = extract_route(data)
        self.assertEqual(route["geometry"]["coordinates"], coords)
        info = route["properties"]
        self.assertEqual((info["distance_m"], info["duration_s"]), (1460, 250))
        self.assertEqual(info["ascent_m"], 5)
        self.assertEqual(info["extras"], props["extras"])

    def test_empty_response(self):
        with self.assertRaises(ValueError):
            extract_route({"features": []})

    def test_invalid_input(self):
        for lon, lat, km in [(181, 0, 5), (0, 91, 5), (0, 0, -1)]:
            with self.assertRaises(ValueError):
                build_request(lon, lat, km, 1)
