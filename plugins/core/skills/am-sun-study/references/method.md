# Method, sources, and limits

## What this skill computes

- Sun altitude and azimuth for a place, date, and clock time.
- Sunrise, sunset, solar noon, and day length for a date.
- Direct-sun hours at a point or on a facade for a date.
- The effect of simple obstructions, given as horizon sectors.
- Sun hours per facade direction on three key dates.

## Equations and source

The script implements the equations in NOAA Global Monitoring
Laboratory, "General Solar Position Calculations"
(https://gml.noaa.gov/grad/solcalc/solareqns.PDF). The declination
and equation-of-time series come from Spencer (1971), as published
in that NOAA note:

- Fractional year: gamma = 2*pi/days * (day_of_year - 1 +
  (hour - 12)/24), with days = 365 or 366 in a leap year.
- Equation of time (minutes) and declination (radians): short
  Fourier series in gamma. The coefficients are in the script.
- True solar time = clock time + equation of time + 4*longitude
  - 60*UTC offset. Hour angle = true solar time / 4 - 180.
- cos(zenith) = sin(lat)*sin(decl) + cos(lat)*cos(decl)*cos(ha).
- Sunrise and sunset use zenith 90.833 degrees. The extra
  0.833 degrees covers refraction and the solar disk radius.

These are public astronomical approximations. The code in this
skill is an original implementation of the published equations.

## Why not Ladybug or pvlib

Checked 2026-12-17:

- Ladybug Tools `ladybug` core library: AGPL-3.0. archi-magic does
  not copy or depend on AGPL code. No Ladybug code is used here.
- pvlib (pvlib-python): BSD-3-Clause, so the license is fine. It
  is built for photovoltaic simulation and pulls in pandas and
  other packages. That weight is not needed for sun position and
  sun hours at design stage. If a later need is irradiance or PV
  yield, pvlib is the first candidate to re-check.
- NREL SPA: higher precision (about 0.0003 degrees). It needs
  more code and data. Design-stage questions do not need it.

## Accuracy and limits

- Altitude and azimuth: about 0.1 to 0.5 degrees.
- Sunrise and sunset: about 1 to 2 minutes at mid latitudes.
- Sun hours: sampled every 5 minutes by default. A sector edge
  can move the result by one sample step.
- The obstruction model is a horizon profile: sectors with one
  top altitude each. It has no reflections, no trees with gaps,
  no sloped or stepped tops inside a sector. Split a stepped
  neighbor into several sectors.
- The script does not guess daylight saving time. Give the UTC
  offset that is in force on the date.
- This is an early-design check. It is not a survey, legal, or
  code-compliance calculation. A local sun-hours rule (for
  example a winter-solstice minimum for dwellings) names its own
  method, dates, and test points. Follow that rule for a filing.

## Common architect questions this answers

- Winter sun: how many direct-sun hours does this facade or room
  get on Dec 21, with the neighbor building in the way?
- Orientation: which facade direction gets the most winter sun
  and the least summer afternoon sun?
- Shading: at what date and time does the sun clear the opposite
  roof edge? Compare noon altitude with the sector altitude.
- Massing: how tall can the south block be before the courtyard
  loses its Dec 21 sun? Turn the sector altitude back into a
  height: height = point height + distance * tan(altitude).
