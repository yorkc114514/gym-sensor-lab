import io
import unittest
import zipfile
from datetime import timedelta

from gym_sensor.data import (Dataset, Sample, TAIPEI, csv_bytes, generate_demo, parse_time,
                             partition_zip, read_csv, select_rows, summarize)


class DataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = generate_demo("2026-12-02", "2026-12-03")

    def test_simulation_is_repeatable_and_marked(self):
        self.assertEqual(self.rows, generate_demo("2026-12-02", "2026-12-03"))
        self.assertEqual(len(self.rows), 1440)
        self.assertTrue(all(r.is_simulated is True for r in self.rows))

    def test_roundtrip_and_timezone(self):
        result = read_csv(csv_bytes(self.rows))
        self.assertEqual(result.rows, self.rows)
        self.assertEqual(parse_time("2026-12-01T16:00:00Z"), parse_time("2026-12-02T00:00"))

    def test_half_open_interval_has_no_overlap(self):
        a = select_rows(self.rows, "2026-12-02T07:00", "2026-12-02T08:00")
        b = select_rows(self.rows, "2026-12-02T08:00", "2026-12-02T09:00")
        self.assertEqual(len(a), 60)
        self.assertEqual(len(b), 60)
        self.assertTrue(set(a).isdisjoint(b))

    def test_daily_window_crosses_midnight(self):
        selected = select_rows(self.rows, "2026-12-02", "2026-12-03", daily_start="22:00", daily_end="02:00")
        self.assertEqual(len(selected), 240)
        self.assertTrue(all(r.sampled_at.hour >= 22 or r.sampled_at.hour < 2 for r in selected))

    def test_invalid_window_and_time(self):
        for start, end, ds, de in [("bad", "2026-12-03", "", ""), ("2026-12-03", "2026-12-02", "", ""),
                                    ("2026-12-02", "2026-12-03", "23:70", "01:00"),
                                    ("2026-12-02", "2026-12-03", "12:00", "")]:
            with self.subTest(start=start, ds=ds), self.assertRaises(ValueError):
                select_rows(self.rows, start, end, daily_start=ds, daily_end=de)

    def test_duplicates_invalid_cells_and_rejected_rows(self):
        raw = b"sampled_at,device_id,temperature_c,humidity_pct,illuminance_lux\n2026-12-02T00:00,a,22,50,4\n2026-12-02T00:00,a,NaN,101,-5\nbad,a,22,50,4\n"
        dataset = read_csv(raw)
        self.assertEqual(len(dataset.rows), 1)
        self.assertIsNone(dataset.rows[0].temperature_c)
        self.assertIsNone(dataset.rows[0].is_simulated)
        self.assertEqual(dataset.quality["duplicate_rows"], 1)
        self.assertEqual(dataset.quality["invalid_cells"], 3)
        self.assertEqual(dataset.quality["rejected_rows"], 1)

    def test_missing_columns_and_encoding(self):
        for raw in [b"a,b\n1,2", b"\xff\xfe"]:
            with self.assertRaises(ValueError):
                read_csv(raw)

    def test_missing_samples_reduce_coverage(self):
        rows = self.rows[10:60]
        summary = summarize(rows, "2026-12-02", "2026-12-02T01:00", ["gym-01"])
        self.assertEqual(summary["expected_slots"], 60)
        self.assertEqual(summary["missing_slots"], 10)
        self.assertEqual(summary["coverage_pct"], 83.33)

    def test_multidevice_coverage_and_no_null_as_zero(self):
        rows = [Sample(parse_time("2026-12-02T00:00"), "a", "A", None, 50, None, True),
                Sample(parse_time("2026-12-02T00:00"), "b", "B", 24, 60, 100, True)]
        summary = summarize(rows, "2026-12-02", "2026-12-02T00:01", ["a", "b"])
        self.assertEqual(summary["coverage_pct"], 100)
        self.assertEqual(summary["metrics"]["temperature_c"]["mean"], 24)
        self.assertEqual(summary["bright_pct"], 100)
        self.assertEqual(summary["valid_light_samples"], 1)

    def test_duplicate_minute_does_not_inflate_coverage(self):
        a = self.rows[0]
        b = Sample(a.sampled_at + timedelta(seconds=20), a.device_id, a.display_name, 24, 50, 0, True)
        summary = summarize([a, b], "2026-12-02", "2026-12-02T00:01", ["gym-01"])
        self.assertEqual(summary["coverage_pct"], 100)

    def test_missing_interval_in_demo(self):
        rows = generate_demo("2026-12-09", "2026-12-10")
        self.assertEqual(len(rows), 1420)
        self.assertFalse(any(r.sampled_at.hour == 14 and r.sampled_at.minute < 20 for r in rows))

    def test_partition_preserves_all_rows_and_paths_are_safe(self):
        rows = self.rows[:60] + self.rows[-60:]
        for by in ["day", "hour", "device"]:
            with self.subTest(by=by):
                with zipfile.ZipFile(io.BytesIO(partition_zip(rows, by))) as archive:
                    files = [n for n in archive.namelist() if n.endswith(".csv")]
                    self.assertEqual(sum(len(read_csv(archive.read(n)).rows) for n in files), 120)
                    self.assertTrue(all("/" not in n and ".." not in n for n in files))
        with self.assertRaises(ValueError):
            partition_zip(rows, "unknown")

    def test_threshold_nan_and_infinite_are_rejected(self):
        for value in [float("nan"), float("inf"), -1]:
            with self.assertRaises(ValueError):
                summarize(self.rows, "2026-12-02", "2026-12-03", ["gym-01"], threshold=value)


if __name__ == "__main__":
    unittest.main()
