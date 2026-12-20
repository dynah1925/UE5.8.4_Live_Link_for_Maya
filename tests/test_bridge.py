import csv
import json
import pathlib
import sys
import tempfile
import unittest
from types import SimpleNamespace

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import bridge

MATRIX = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 10, 20, 30, 1]


class BridgeTests(unittest.TestCase):
    def parse(self, obj):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "profile.json"
            path.write_text(json.dumps(obj), "utf-8-sig")
            return bridge.profile(path)

    def test_profile(self):
        self.assertEqual(self.parse({}), dict(subjects=[], props=[]))
        self.assertEqual(len(bridge.profile(ROOT / "profile.example.json")["subjects"]), 2)
        for obj in (
            {"unknown": 1},
            {"props": None},
            {"subjects": [{}]},
            {"props": [{"actor": "A", "node": "|a"}, {"actor": "a", "node": "|b"}]},
            {"props": [{"node": str(i), "actor": str(i)} for i in range(33)]},
        ):
            with self.assertRaises(ValueError):
                self.parse(obj)

    def test_prop(self):
        self.assertEqual(bridge.transform(MATRIX), [10, 30, 20, 0, 0, 0])
        self.assertEqual(bridge.transform(MATRIX, True), [10, -20, 30, 0, 0, 0])
        self.assertTrue(bridge.near([1, 2, 3, 180], [1, 2, 3, -180]))
        self.assertFalse(bridge.near([1, 2, 3, 180], [361, 2, 3, 180]))

    def test_camera(self):
        self.assertTrue(
            bridge.near(bridge.camera(MATRIX, False, 45, 1, 1), [10, 30, 20, 0, -90, 0, 45])
        )
        self.assertEqual(bridge.wire.gate((0, 0, 1920, 1080), 1), (420, 0, 1080, 1080))

    def test_tick(self):
        rate = SimpleNamespace(numerator=24000, denominator=1)
        self.assertEqual(bridge.tick_at(1, 24, rate), 1000)
        self.assertEqual(bridge.tick_at(-24, 24, rate), -24000)
        self.assertEqual(bridge.tick_at(24, 24000 / 1001, rate), 24024)

    def test_validation(self):
        cfg = self.parse({})
        pkt = dict(
            version=bridge.VERSION, profile=bridge.signature(cfg), sequence=True, fps=24, frame=1
        )
        bridge.validate(pkt, cfg)
        for bad in [
            dict(profile="invalid"),
            dict(fps=0),
            dict(frame=float("nan")),
            dict(props=[[1] * 6]),
            dict(slot=2, camera=[1] * 6 + [60]),
        ]:
            with self.assertRaises(ValueError):
                bridge.validate({**pkt, **bad}, cfg)

    def test_benchmark_record(self):
        with (ROOT / "docs" / "sync-24.csv").open() as f:
            rows = list(csv.DictReader(f))
        self.assertEqual([int(x["frame"]) for x in rows], list(range(1, 145)))
        self.assertTrue(all(0 < float(x["round_trip_ms"]) < 1000 / 24 for x in rows))

    @unittest.skipUnless(sys.platform == "win32", "Windows shared memory")
    def test_channel(self):
        import os

        key = "test_" + str(os.getpid())
        tx = bridge.wire.Channel(key)
        rx = bridge.wire.Channel(key, receiver=True)
        try:
            tx.send(dict(frame=24))
            self.assertEqual(rx.read(), dict(frame=24))
            self.assertIsNone(rx.read(age=0))
            rx.send(dict(status="ok"))
            self.assertEqual(tx.read(), dict(status="ok"))
            with self.assertRaises(ValueError):
                tx.send(dict(oversize="." * 18000))
        finally:
            tx.close()
            rx.close()


if __name__ == "__main__":
    unittest.main()
