"""Tests for plugins/core/skills/am-sun-study/scripts/sun_study.py.

Known-value checks use published almanac values for New York City
(40.7128, -74.0060): 2026-12-21 sunrise about 07:16 EST, sunset
about 16:32 EST, solar-noon altitude about 25.9 degrees
(90 - |40.71 - (-23.44)|); 2026-06-21 sunrise about 05:25 EDT,
sunset about 20:30 EDT, noon altitude about 72.7 degrees.
Tolerances cover the NOAA approximation (about 0.1-0.5 degrees,
1-2 minutes).

Run with pytest (as CI does) or with the standard library:
    python -m unittest discover -s tests -v
"""

import sys
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

import sun_study as sun

NYC = (40.7128, -74.0060)


def minutes(clock):
    h, m = clock.split(":")
    return int(h) * 60 + int(m)


class DaySummaryTest(unittest.TestCase):
    def test_winter_solstice_new_york(self):
        d = sun.day_summary(NYC[0], NYC[1], date(2026, 12, 21), -5)
        self.assertAlmostEqual(minutes(d["sunrise"]),
                               minutes("07:16"), delta=3)
        self.assertAlmostEqual(minutes(d["sunset"]),
                               minutes("16:32"), delta=3)
        self.assertAlmostEqual(d["noon_altitude_deg"], 25.9, delta=0.6)
        self.assertAlmostEqual(d["declination_deg"], -23.44, delta=0.3)
        self.assertAlmostEqual(d["day_length_hours"], 9.25, delta=0.1)
        # Winter sunrise is south of east, sunset south of west.
        self.assertGreater(d["sunrise_azimuth_deg"], 90)
        self.assertLess(d["sunset_azimuth_deg"], 270)

    def test_summer_solstice_new_york(self):
        d = sun.day_summary(NYC[0], NYC[1], date(2026, 6, 21), -4)
        self.assertAlmostEqual(minutes(d["sunrise"]),
                               minutes("05:25"), delta=3)
        self.assertAlmostEqual(minutes(d["sunset"]),
                               minutes("20:30"), delta=3)
        self.assertAlmostEqual(d["noon_altitude_deg"], 72.7, delta=0.6)
        self.assertAlmostEqual(d["declination_deg"], 23.44, delta=0.3)
        # Summer sunrise is north of east.
        self.assertLess(d["sunrise_azimuth_deg"], 90)

    def test_equinox_equator_noon_overhead(self):
        d = sun.day_summary(0.0, 0.0, date(2026, 3, 20), 0)
        self.assertGreater(d["noon_altitude_deg"], 88.0)
        self.assertAlmostEqual(d["day_length_hours"], 12.1, delta=0.2)

    def test_polar_day_and_night(self):
        june = sun.day_summary(80.0, 0.0, date(2026, 6, 21), 0)
        dec = sun.day_summary(80.0, 0.0, date(2026, 12, 21), 0)
        self.assertEqual(june["state"], "polar_day")
        self.assertEqual(june["day_length_hours"], 24.0)
        self.assertEqual(dec["state"], "polar_night")
        self.assertEqual(dec["day_length_hours"], 0.0)

    def test_southern_hemisphere_seasons_swap(self):
        # Sydney: December noon sun is high and to the north.
        d = sun.day_summary(-33.8688, 151.2093, date(2026, 12, 21), 11)
        self.assertGreater(d["noon_altitude_deg"], 75.0)
        self.assertLess(min(d["noon_azimuth_deg"],
                            360 - d["noon_azimuth_deg"]), 5.0)


class PositionTest(unittest.TestCase):
    def test_solar_noon_azimuth_is_south(self):
        # 11:54 EST = 16:54 UTC on 2026-12-21 in New York.
        pos = sun.solar_position(
            NYC[0], NYC[1],
            datetime(2026, 12, 21, 16, 54, tzinfo=timezone.utc))
        self.assertAlmostEqual(pos["azimuth_deg"], 180.0, delta=2.0)
        self.assertAlmostEqual(pos["altitude_deg"], 25.9, delta=0.6)
        self.assertTrue(pos["is_up"])

    def test_midnight_sun_is_down(self):
        pos = sun.solar_position(
            NYC[0], NYC[1],
            datetime(2026, 12, 21, 5, 0, tzinfo=timezone.utc))
        self.assertLess(pos["altitude_deg"], 0)
        self.assertFalse(pos["is_up"])

    def test_bad_latitude_rejected(self):
        with self.assertRaises(ValueError):
            sun.solar_position(91.0, 0.0,
                               datetime(2026, 1, 1,
                                        tzinfo=timezone.utc))


class SunHoursTest(unittest.TestCase):
    def test_open_point_matches_day_length(self):
        h = sun.sun_hours(NYC[0], NYC[1], date(2026, 12, 21), -5)
        self.assertAlmostEqual(h["sun_hours"], 9.25, delta=0.2)
        self.assertEqual(h["blocked_hours"], 0.0)

    def test_south_facade_winter_north_facade_none(self):
        south = sun.sun_hours(NYC[0], NYC[1], date(2026, 12, 21), -5,
                              facade_azimuth=180)
        north = sun.sun_hours(NYC[0], NYC[1], date(2026, 12, 21), -5,
                              facade_azimuth=0)
        self.assertGreater(south["sun_hours"], 8.5)
        self.assertEqual(north["sun_hours"], 0.0)

    def test_obstruction_sector_blocks(self):
        # A tall block due south: sector 150-210 deg up to 40 deg.
        # Winter noon altitude is about 26 deg, so midday is lost.
        open_h = sun.sun_hours(NYC[0], NYC[1], date(2026, 12, 21), -5)
        blocked = sun.sun_hours(
            NYC[0], NYC[1], date(2026, 12, 21), -5,
            sectors=[sun.parse_sector("150,210,40")])
        self.assertLess(blocked["sun_hours"], open_h["sun_hours"])
        self.assertGreater(blocked["blocked_hours"], 2.0)

    def test_sector_wraps_past_north(self):
        sectors = [sun.parse_sector("350,10,30")]
        self.assertEqual(sun.horizon_altitude(0, sectors), 30.0)
        self.assertEqual(sun.horizon_altitude(180, sectors), 0.0)

    def test_sector_from_obstacle_geometry(self):
        # Top 30 m at 30 m distance from a ground point: 45 degrees.
        az_from, az_to, alt = sun.sector_from_obstacle(
            bearing_deg=180, width_deg=60, top_height=30, distance=30)
        self.assertAlmostEqual(alt, 45.0, delta=0.01)
        self.assertEqual((az_from, az_to), (150.0, 210.0))
        # Same block from a point at 30 m height: no block.
        _, _, alt2 = sun.sector_from_obstacle(
            180, 60, top_height=30, distance=30, point_height=30)
        self.assertEqual(alt2, 0.0)

    def test_orientation_table_shape(self):
        table = sun.orientation_table(NYC[0], NYC[1], 2026, -5,
                                      [180, 0])
        rows = {r["facade_azimuth_deg"]: r for r in table["rows"]}
        self.assertGreater(rows[180]["2026-12-21"], 8.5)
        self.assertEqual(rows[0]["2026-12-21"], 0.0)
        self.assertGreater(rows[0]["2026-06-21"], 5.0)


if __name__ == "__main__":
    unittest.main()
