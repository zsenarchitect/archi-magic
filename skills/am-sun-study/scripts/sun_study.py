#!/usr/bin/env python3
"""Sun position, sun hours, and simple obstruction checks.

Pure Python 3 standard library. No external dependency.

Method: the NOAA "General Solar Position Calculations" equations
(NOAA Global Monitoring Laboratory), which use the Fourier series
for solar declination and equation of time from Spencer (1971).
The formulas are public astronomical approximations. This file is
an original implementation of those published equations. It does
not use or copy Ladybug Tools code (AGPL-3.0) or pvlib code.

Accuracy: altitude and azimuth are good to about 0.1-0.5 degrees,
sunrise and sunset to about 1-2 minutes at mid latitudes. That is
enough for early design questions (orientation, winter sun hours,
rough obstruction). It is not a survey, legal, or code-compliance
calculation. For a compliance sun-hours rule, use the method and
the test points that the local rule names.

Angles: latitude north positive, longitude east positive.
Azimuth is degrees clockwise from true north (east 90, south 180).
Altitude is degrees above the horizon. Times in the CLI are local
clock times with an explicit UTC offset in hours (for example -5
for US Eastern Standard Time, +8 for China Standard Time). The
script does not guess daylight saving time; the caller gives the
offset that is in force on the date.

Subcommands (all print one JSON object):
    position  sun altitude/azimuth at one date and clock time
    day       sunrise, sunset, solar noon, day length, noon altitude
    hours     direct-sun hours at a point or on a facade for one
              date, with optional obstruction sectors
    orient    sun hours for several facade azimuths on the key
              dates (winter solstice, equinox, summer solstice)

Obstruction model: a list of horizon sectors. Each sector is
"az_from,az_to,alt_deg": between azimuths az_from and az_to
(clockwise, may wrap past 360), anything below alt_deg is blocked.
Use `sector` values from a neighbor building: altitude of its top
edge as seen from the test point, atan((top - point) / distance).
"""

import argparse
import json
import math
import sys
from datetime import date, datetime, timedelta, timezone

# Zenith angle at sunrise/sunset: 90 deg + 0.833 deg for refraction
# and the solar disk radius (NOAA convention).
SUNRISE_ZENITH_DEG = 90.833


def _check_lat_lon(lat, lon):
    if not -90.0 <= lat <= 90.0:
        raise ValueError("latitude must be between -90 and 90")
    if not -180.0 <= lon <= 180.0:
        raise ValueError("longitude must be between -180 and 180")


def declination_and_eqtime(moment_utc):
    """Solar declination (radians) and equation of time (minutes).

    NOAA fractional-year series (Spencer 1971 coefficients).
    """
    start = datetime(moment_utc.year, 1, 1, tzinfo=timezone.utc)
    day_of_year = (moment_utc - start).days + 1
    days_in_year = 366 if _is_leap(moment_utc.year) else 365
    hour = moment_utc.hour + moment_utc.minute / 60.0 \
        + moment_utc.second / 3600.0
    gamma = 2.0 * math.pi / days_in_year * (day_of_year - 1
                                            + (hour - 12.0) / 24.0)
    eqtime = 229.18 * (0.000075
                       + 0.001868 * math.cos(gamma)
                       - 0.032077 * math.sin(gamma)
                       - 0.014615 * math.cos(2 * gamma)
                       - 0.040849 * math.sin(2 * gamma))
    decl = (0.006918
            - 0.399912 * math.cos(gamma)
            + 0.070257 * math.sin(gamma)
            - 0.006758 * math.cos(2 * gamma)
            + 0.000907 * math.sin(2 * gamma)
            - 0.002697 * math.cos(3 * gamma)
            + 0.00148 * math.sin(3 * gamma))
    return decl, eqtime


def _is_leap(year):
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def solar_position(lat, lon, moment_utc):
    """Altitude and azimuth (degrees) of the sun at a UTC moment."""
    _check_lat_lon(lat, lon)
    if moment_utc.tzinfo is None:
        raise ValueError("moment_utc must carry a timezone")
    moment_utc = moment_utc.astimezone(timezone.utc)
    decl, eqtime = declination_and_eqtime(moment_utc)
    utc_minutes = (moment_utc.hour * 60 + moment_utc.minute
                   + moment_utc.second / 60.0)
    # True solar time and hour angle (NOAA).
    tst = (utc_minutes + eqtime + 4.0 * lon) % 1440.0
    hour_angle_deg = tst / 4.0 - 180.0
    lat_r = math.radians(lat)
    ha_r = math.radians(hour_angle_deg)
    cos_zenith = (math.sin(lat_r) * math.sin(decl)
                  + math.cos(lat_r) * math.cos(decl) * math.cos(ha_r))
    cos_zenith = max(-1.0, min(1.0, cos_zenith))
    zenith_deg = math.degrees(math.acos(cos_zenith))
    altitude_deg = 90.0 - zenith_deg
    # Azimuth clockwise from north. atan2 form of the NOAA relation;
    # stable except when the sun is at the zenith.
    y = -math.cos(decl) * math.sin(ha_r)
    x = (math.sin(decl) * math.cos(lat_r)
         - math.cos(decl) * math.sin(lat_r) * math.cos(ha_r))
    azimuth_deg = math.degrees(math.atan2(y, x)) % 360.0
    return {
        "altitude_deg": round(altitude_deg, 3),
        "azimuth_deg": round(azimuth_deg, 3),
        "declination_deg": round(math.degrees(decl), 3),
        "equation_of_time_min": round(eqtime, 2),
        "hour_angle_deg": round(hour_angle_deg, 3),
        "is_up": altitude_deg > -0.833,
    }


def _sunrise_hour_angle_deg(lat, decl):
    """Hour angle at sunrise; None for polar day, negative marker
    for polar night. Returns (state, hour_angle_deg)."""
    lat_r = math.radians(lat)
    cos_ha = (math.cos(math.radians(SUNRISE_ZENITH_DEG))
              / (math.cos(lat_r) * math.cos(decl))
              - math.tan(lat_r) * math.tan(decl))
    if cos_ha < -1.0:
        return "polar_day", 180.0
    if cos_ha > 1.0:
        return "polar_night", 0.0
    return "normal", math.degrees(math.acos(cos_ha))


def day_summary(lat, lon, day, utc_offset_hours):
    """Sunrise/sunset/solar noon in local clock time for one date."""
    _check_lat_lon(lat, lon)
    # Declination and equation of time at local noon, in UTC.
    noon_utc = datetime(day.year, day.month, day.day, 12, 0,
                        tzinfo=timezone.utc) \
        - timedelta(hours=utc_offset_hours)
    decl, eqtime = declination_and_eqtime(noon_utc)
    state, ha_deg = _sunrise_hour_angle_deg(lat, decl)
    solar_noon_utc_min = 720.0 - 4.0 * lon - eqtime
    offset_min = utc_offset_hours * 60.0

    def clock(utc_min):
        local = (utc_min + offset_min) % 1440.0
        h = int(local // 60)
        m = int(round(local - h * 60))
        if m == 60:
            h = (h + 1) % 24
            m = 0
        return "%02d:%02d" % (h, m)

    noon_pos = solar_position(
        lat, lon,
        datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
        + timedelta(minutes=solar_noon_utc_min))
    result = {
        "date": day.isoformat(),
        "latitude": lat,
        "longitude": lon,
        "utc_offset_hours": utc_offset_hours,
        "state": state,
        "declination_deg": round(math.degrees(decl), 3),
        "solar_noon": clock(solar_noon_utc_min),
        "noon_altitude_deg": noon_pos["altitude_deg"],
        "noon_azimuth_deg": noon_pos["azimuth_deg"],
    }
    if state == "normal":
        sunrise_utc = solar_noon_utc_min - 4.0 * ha_deg
        sunset_utc = solar_noon_utc_min + 4.0 * ha_deg
        base = datetime(day.year, day.month, day.day,
                        tzinfo=timezone.utc)
        rise_pos = solar_position(lat, lon,
                                  base + timedelta(minutes=sunrise_utc))
        set_pos = solar_position(lat, lon,
                                 base + timedelta(minutes=sunset_utc))
        result.update({
            "sunrise": clock(sunrise_utc),
            "sunset": clock(sunset_utc),
            "day_length_hours": round(2.0 * ha_deg / 15.0, 3),
            "sunrise_azimuth_deg": rise_pos["azimuth_deg"],
            "sunset_azimuth_deg": set_pos["azimuth_deg"],
        })
    elif state == "polar_day":
        result["day_length_hours"] = 24.0
    else:
        result["day_length_hours"] = 0.0
    return result


def parse_sector(text):
    """Parse 'az_from,az_to,alt_deg' into a tuple of floats."""
    parts = text.split(",")
    if len(parts) != 3:
        raise ValueError(
            "sector must be 'az_from,az_to,alt_deg', got %r" % text)
    az_from, az_to, alt = (float(p) for p in parts)
    if not 0.0 <= alt <= 90.0:
        raise ValueError("sector altitude must be between 0 and 90")
    return (az_from % 360.0, az_to % 360.0, alt)


def sector_from_obstacle(bearing_deg, width_deg, top_height,
                         distance, point_height=0.0):
    """Horizon sector for one neighbor block seen from a point.

    bearing_deg: azimuth from the point to the block center.
    width_deg: angular width of the block from the point.
    top_height / point_height / distance: same unit (meters).
    """
    if distance <= 0:
        raise ValueError("distance must be positive")
    alt = math.degrees(math.atan2(top_height - point_height, distance))
    half = width_deg / 2.0
    return ((bearing_deg - half) % 360.0,
            (bearing_deg + half) % 360.0, max(0.0, alt))


def _azimuth_in_sector(azimuth, az_from, az_to):
    if az_from <= az_to:
        return az_from <= azimuth <= az_to
    return azimuth >= az_from or azimuth <= az_to


def horizon_altitude(azimuth_deg, sectors):
    """Highest blocking altitude at one azimuth (0 = open)."""
    blocked = 0.0
    for az_from, az_to, alt in sectors:
        if _azimuth_in_sector(azimuth_deg % 360.0, az_from, az_to):
            blocked = max(blocked, alt)
    return blocked


def _angle_diff(a, b):
    return abs((a - b + 180.0) % 360.0 - 180.0)


def sun_hours(lat, lon, day, utc_offset_hours, sectors=(),
              facade_azimuth=None, step_minutes=5):
    """Direct-sun hours for one date at a point or on a facade.

    A sample counts when the sun is above the horizon profile.
    With facade_azimuth, the sun must also be in front of the
    facade (within 90 degrees of its outward normal). Samples are
    taken every step_minutes of local clock time; each sun sample
    counts step_minutes. The first and last sun times are reported.
    """
    _check_lat_lon(lat, lon)
    if step_minutes <= 0 or 1440 % step_minutes:
        raise ValueError("step_minutes must divide 1440")
    base_utc = datetime(day.year, day.month, day.day,
                        tzinfo=timezone.utc) \
        - timedelta(hours=utc_offset_hours)
    sun_samples = 0
    first = None
    last = None
    blocked_samples = 0
    for minute in range(0, 1440, step_minutes):
        pos = solar_position(lat, lon,
                             base_utc + timedelta(minutes=minute))
        if pos["altitude_deg"] <= 0.0:
            continue
        if facade_azimuth is not None and _angle_diff(
                pos["azimuth_deg"], facade_azimuth) >= 90.0:
            continue
        if pos["altitude_deg"] <= horizon_altitude(
                pos["azimuth_deg"], sectors):
            blocked_samples += 1
            continue
        sun_samples += 1
        clock = "%02d:%02d" % (minute // 60, minute % 60)
        if first is None:
            first = clock
        last = clock
    return {
        "date": day.isoformat(),
        "facade_azimuth_deg": facade_azimuth,
        "sun_hours": round(sun_samples * step_minutes / 60.0, 3),
        "blocked_hours": round(blocked_samples * step_minutes / 60.0, 3),
        "first_sun": first,
        "last_sun": last,
        "step_minutes": step_minutes,
    }


def orientation_table(lat, lon, year, utc_offset_hours,
                      facade_azimuths, sectors=()):
    """Sun hours per facade azimuth on the three key dates.

    Key dates use the northern-hemisphere names by calendar date:
    Dec 21 (winter solstice), Mar 20 (equinox), Jun 21 (summer
    solstice). In the southern hemisphere the seasons swap; the
    dates and the numbers stay correct.
    """
    key_dates = [date(year, 12, 21), date(year, 3, 20),
                 date(year, 6, 21)]
    rows = []
    for azimuth in facade_azimuths:
        row = {"facade_azimuth_deg": azimuth}
        for key in key_dates:
            row[key.isoformat()] = sun_hours(
                lat, lon, key, utc_offset_hours, sectors,
                facade_azimuth=azimuth)["sun_hours"]
        rows.append(row)
    return {"latitude": lat, "longitude": lon, "rows": rows}


def _parse_date(text):
    return date.fromisoformat(text)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Sun position and sun-hours study (NOAA "
                    "equations, standard library only).")
    sub = parser.add_subparsers(dest="command", required=True)

    def common(p):
        p.add_argument("--lat", type=float, required=True)
        p.add_argument("--lon", type=float, required=True)
        p.add_argument("--utc-offset", type=float, required=True,
                       help="hours from UTC in force on the date, "
                            "for example -5 or 8")

    p = sub.add_parser("position")
    common(p)
    p.add_argument("--date", required=True)
    p.add_argument("--time", required=True, help="local clock HH:MM")

    p = sub.add_parser("day")
    common(p)
    p.add_argument("--date", required=True)

    p = sub.add_parser("hours")
    common(p)
    p.add_argument("--date", required=True)
    p.add_argument("--facade-azimuth", type=float, default=None)
    p.add_argument("--sector", action="append", default=[],
                   help="'az_from,az_to,alt_deg'; repeatable")
    p.add_argument("--step-minutes", type=int, default=5)

    p = sub.add_parser("orient")
    common(p)
    p.add_argument("--year", type=int, required=True)
    p.add_argument("--facade-azimuth", type=float, action="append",
                   required=True, help="repeatable")
    p.add_argument("--sector", action="append", default=[])

    args = parser.parse_args(argv)
    try:
        if args.command == "position":
            day = _parse_date(args.date)
            hour, minute = (int(v) for v in args.time.split(":"))
            local = datetime(day.year, day.month, day.day,
                             hour, minute, tzinfo=timezone.utc)
            moment_utc = local - timedelta(hours=args.utc_offset)
            result = solar_position(args.lat, args.lon, moment_utc)
            result["date"] = args.date
            result["time"] = args.time
        elif args.command == "day":
            result = day_summary(args.lat, args.lon,
                                 _parse_date(args.date),
                                 args.utc_offset)
        elif args.command == "hours":
            result = sun_hours(
                args.lat, args.lon, _parse_date(args.date),
                args.utc_offset,
                sectors=[parse_sector(s) for s in args.sector],
                facade_azimuth=args.facade_azimuth,
                step_minutes=args.step_minutes)
        else:
            result = orientation_table(
                args.lat, args.lon, args.year, args.utc_offset,
                args.facade_azimuth,
                sectors=[parse_sector(s) for s in args.sector])
    except ValueError as exc:
        print(json.dumps({"error": str(exc)}))
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
