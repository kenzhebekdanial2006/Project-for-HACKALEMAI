import unittest
from datetime import datetime, timezone

from scripts.forecast_audit import HOUR, compare, parse, report

START = datetime(2026, 9, 23, 12, tzinfo=timezone.utc)


def series(*values):
    return {("WT-01", START + i * HOUR): v for i, v in enumerate(values) if v is not None}


class ForecastAuditTests(unittest.TestCase):
    def test_join_in_utc_preserves_zero(self):
        forecasts = parse({"forecasts": [{"time": "2026-09-23T17:00:00+05:00",
                           "turbine": "WT_1", "predicted_power": .42}]}, True)
        readings = parse({"readings": [{"timestamp": "2026-09-23T12:00:00Z",
                          "turbineId": "WT-01", "power": 0}]})
        self.assertEqual(compare(forecasts, readings, "WT-01")[1]["bias"], 42)

    def test_metrics_and_drop(self):
        _, result = compare(series(60, 50), series(90, 10), "WT-01")
        self.assertEqual(result["mae"], 35)
        self.assertEqual(result["bias"], 5)
        self.assertAlmostEqual(result["rmse"], 1250 ** .5)
        self.assertEqual(result["worst"], (START + HOUR, 40))
        self.assertEqual(result["drop"], (START + HOUR, 80, 10))

    def test_gaps_are_excluded(self):
        rows, result = compare(series(80, 75, 20), series(80, None, 20), "WT-01")
        self.assertEqual(len(rows), 3)
        self.assertEqual(result["count"], 2)
        self.assertEqual(result["mae"], 0)
        self.assertIsNone(result["drop"])

    def test_separate_turbines(self):
        predictions = series(10) | {("WT-02", START): 50}
        html = report(predictions, series(10))
        self.assertIn("WT-02 · 0/1", html)
        self.assertIn("WT-01 · 1/1", html)

    def test_invalid_telemetry(self):
        row = dict(timestamp=START.isoformat(), turbineId="WT-01", power=.4)
        for rows in ([row, row], [dict(row, timestamp="2026-09-23T12:00")],
                     [dict(row, timestamp="2026-09-23T12:01Z")],
                     [dict(row, power=True)], [dict(row, power=float("nan"))],
                     [dict(row, power=42)]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                parse({"readings": rows})
