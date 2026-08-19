"""
Core coordinate conversion logic for Geodex.

Design principle: this module is pure, deterministic arithmetic. No LLM,
no external calls. Coordinate conversion is math, not language, so it
lives here as plain, fully-tested functions -- never delegated to a model.

Handles:
  - Decimal Degrees (DD)          e.g.  40.7128
  - Degrees Minutes Seconds (DMS) e.g.  40 deg 42' 46.08" N

Both latitude and longitude are supported, with axis-appropriate range
validation (-90..90 for latitude, -180..180 for longitude) and correct
handling of the classic edge cases:
  - rounding carry (59.9999" seconds rounding up to 60)
  - sign vs. hemisphere-letter conflicts
  - a variety of degree/minute/second symbol styles on input
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

Axis = Literal["lat", "lon"]

_AXIS_BOUNDS: dict[Axis, float] = {"lat": 90.0, "lon": 180.0}
_POSITIVE_HEMI: dict[Axis, str] = {"lat": "N", "lon": "E"}
_NEGATIVE_HEMI: dict[Axis, str] = {"lat": "S", "lon": "W"}
_VALID_HEMI: dict[Axis, set[str]] = {"lat": {"N", "S"}, "lon": {"E", "W"}}


class CoordinateError(ValueError):
    """Raised for any invalid coordinate input, with a message written to
    be useful to an LLM or a human reading the error, not just correct."""


@dataclass(frozen=True)
class DMS:
    degrees: int
    minutes: int
    seconds: float
    hemisphere: str
    axis: Axis

    def formatted(self, precision: int = 2) -> str:
        symbol = {"lat": "°", "lon": "°"}[self.axis]
        return (
            f"{self.degrees}{symbol}{self.minutes}'"
            f"{self.seconds:.{precision}f}\"{self.hemisphere}"
        )


def _validate_axis(axis: str) -> Axis:
    if axis not in _AXIS_BOUNDS:
        raise CoordinateError(f"axis must be 'lat' or 'lon', got {axis!r}")
    return axis  # type: ignore[return-value]


def dd_to_dms(value: float, axis: Axis, precision: int = 4) -> DMS:
    """Convert a signed decimal-degree value to degrees/minutes/seconds.

    Args:
        value: signed decimal degrees, e.g. -74.0060 (west) or 40.7128 (north)
        axis: 'lat' (bounds -90..90) or 'lon' (bounds -180..180)
        precision: decimal places to round seconds to before carry-checking

    Raises:
        CoordinateError: if value is outside the valid range for the axis.
    """
    axis = _validate_axis(axis)
    bound = _AXIS_BOUNDS[axis]
    if not -bound <= value <= bound:
        other = "lon" if axis == "lat" else "lat"
        raise CoordinateError(
            f"{axis} value {value} is out of range (-{bound} to {bound}). "
            f"If this was meant as {other}, retry with axis='{other}'."
        )

    hemisphere = _NEGATIVE_HEMI[axis] if value < 0 else _POSITIVE_HEMI[axis]
    magnitude = abs(value)

    degrees = int(magnitude)
    remainder = (magnitude - degrees) * 60
    minutes = int(remainder)
    seconds = round((remainder - minutes) * 60, precision)

    # Rounding carry: 59.99999... seconds rounds to 60 -> bump minutes,
    # which may itself roll minutes to 60 -> bump degrees. Without this,
    # results like 40 deg 42' 60.00" (invalid) leak out instead of
    # 40 deg 43' 0.00".
    if seconds >= 60:
        seconds -= 60
        minutes += 1
    if minutes >= 60:
        minutes -= 60
        degrees += 1

    return DMS(degrees=degrees, minutes=minutes, seconds=seconds, hemisphere=hemisphere, axis=axis)


def dms_to_dd(
    degrees: int,
    minutes: int,
    seconds: float,
    hemisphere: str,
    axis: Axis | None = None,
    precision: int = 8,
) -> float:
    """Convert degrees/minutes/seconds + hemisphere letter to signed decimal degrees.

    axis is optional: if omitted it is inferred from the hemisphere letter
    (N/S -> lat, E/W -> lon). Pass it explicitly when you already know the
    axis, so a typo'd hemisphere letter is caught rather than silently
    misinterpreted.
    """
    hemisphere = hemisphere.strip().upper()

    if axis is None:
        if hemisphere in _VALID_HEMI["lat"]:
            axis = "lat"
        elif hemisphere in _VALID_HEMI["lon"]:
            axis = "lon"
        else:
            raise CoordinateError(
                f"hemisphere must be one of N, S, E, W -- got {hemisphere!r}"
            )
    else:
        axis = _validate_axis(axis)
        if hemisphere not in _VALID_HEMI[axis]:
            expected = "/".join(sorted(_VALID_HEMI[axis]))
            raise CoordinateError(
                f"axis='{axis}' expects hemisphere {expected}, got {hemisphere!r}"
            )

    if degrees < 0:
        raise CoordinateError(
            "degrees must be non-negative; encode direction via the "
            "hemisphere letter, not a negative degrees value"
        )
    if not (0 <= minutes < 60):
        raise CoordinateError(f"minutes must be in [0, 60), got {minutes}")
    if not (0 <= seconds < 60):
        raise CoordinateError(f"seconds must be in [0, 60), got {seconds}")

    magnitude = degrees + minutes / 60 + seconds / 3600
    bound = _AXIS_BOUNDS[axis]
    if magnitude > bound:
        raise CoordinateError(
            f"resulting {axis} magnitude {magnitude} exceeds {bound}"
        )

    sign = -1 if hemisphere in _NEGATIVE_HEMI.values() else 1
    return round(sign * magnitude, precision)


# --- Flexible string parsing -------------------------------------------
#
# Accepts common DMS symbol variants so callers don't need to pre-clean
# input: degree marks (deg, °, º, d), minute marks ('  , min, m, ′),
# second marks ("  , sec, s, ″), with or without spaces, with the
# hemisphere letter leading or trailing.

_DMS_PATTERN = re.compile(
    r"""
    ^\s*
    (?P<hemi_pre>[NSEWnsew])?\s*
    (?P<deg>\d+(?:\.\d+)?)\s*(?:deg\.?|°|º|d)?\s*
    (?:
        (?P<min>\d+(?:\.\d+)?)\s*(?:min\.?|'|′|m)?\s*
        (?:
            (?P<sec>\d+(?:\.\d+)?)\s*(?:sec\.?|"|″|s)?\s*
        )?
    )?
    (?P<hemi_post>[NSEWnsew])?
    \s*$
    """,
    re.VERBOSE,
)


def parse_dms_string(text: str, axis: Axis | None = None) -> DMS:
    """Parse a DMS coordinate string in any common symbol style, e.g.:

        40°42'46.08"N
        40 deg 42 min 46.08 sec N
        N40 42 46.08
        74d0m21.0sW

    Returns a DMS dataclass; use dms_to_dd(**vars) to get the decimal value,
    or call dms_string_to_dd() below to do both in one step.
    """
    match = _DMS_PATTERN.match(text)
    if not match:
        raise CoordinateError(
            f"could not parse {text!r} as a DMS coordinate. Expected something "
            "like 40°42'46.08\"N or 40 deg 42 min 46.08 sec N."
        )

    hemi = match.group("hemi_pre") or match.group("hemi_post")
    if not hemi:
        raise CoordinateError(
            f"{text!r} has no hemisphere letter (N/S/E/W) -- add one so the "
            "sign and axis are unambiguous."
        )
    hemi = hemi.upper()

    degrees = float(match.group("deg"))
    minutes = float(match.group("min") or 0)
    seconds = float(match.group("sec") or 0)

    if degrees != int(degrees):
        raise CoordinateError(
            f"degrees must be a whole number in DMS, got {degrees} -- "
            "did you mean to supply a decimal-degree value instead?"
        )

    inferred_axis = "lat" if hemi in _VALID_HEMI["lat"] else "lon"
    if axis is not None and axis != inferred_axis:
        raise CoordinateError(
            f"hemisphere {hemi!r} implies axis='{inferred_axis}', but "
            f"axis='{axis}' was requested"
        )

    return DMS(
        degrees=int(degrees),
        minutes=int(minutes),
        seconds=seconds,
        hemisphere=hemi,
        axis=inferred_axis,
    )


def dms_string_to_dd(text: str, axis: Axis | None = None) -> float:
    """Parse a DMS string and return signed decimal degrees in one call."""
    dms = parse_dms_string(text, axis=axis)
    return dms_to_dd(dms.degrees, dms.minutes, dms.seconds, dms.hemisphere, axis=dms.axis)
