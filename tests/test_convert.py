"""
Tests for app/convert.py.

Two layers:
  1. Hand-picked cases covering the known trap cases (rounding carry,
     hemisphere/sign, range validation, symbol variants).
  2. Property-based round-trip tests (Hypothesis): for any valid decimal
     degree value, dd_to_dms -> dms_to_dd should return (approximately)
     the original value. This is what actually catches the rollover bug
     -- specific examples alone tend to miss it.
"""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.convert import (
    CoordinateError,
    dd_to_dms,
    dms_string_to_dd,
    dms_to_dd,
    parse_dms_string,
)

# --- dd_to_dms -----------------------------------------------------------


def test_dd_to_dms_basic_north_east():
    result = dd_to_dms(40.7128, "lat")
    assert result.degrees == 40
    assert result.minutes == 42
    assert result.seconds == pytest.approx(46.08, abs=0.01)
    assert result.hemisphere == "N"


def test_dd_to_dms_negative_is_south():
    result = dd_to_dms(-33.8688, "lat")
    assert result.hemisphere == "S"
    assert result.degrees == 33


def test_dd_to_dms_negative_is_west():
    result = dd_to_dms(-74.0060, "lon")
    assert result.hemisphere == "W"
    assert result.degrees == 74


def test_dd_to_dms_zero():
    result = dd_to_dms(0.0, "lat")
    assert (result.degrees, result.minutes, result.seconds) == (0, 0, 0)
    assert result.hemisphere == "N"  # convention: zero is non-negative


def test_dd_to_dms_seconds_rollover_carry():
    # Constructed so raw seconds would round to 60.0 before the carry fix.
    # 1 + 59/60 + 59.9999/3600 degrees -> should NOT come back as
    # "1 deg 59' 60.00\"" (invalid); must carry to "2 deg 0' 0.00\"".
    value = 1 + 59 / 60 + 59.99999 / 3600
    result = dd_to_dms(value, "lat", precision=2)
    assert result.seconds < 60
    assert result.minutes < 60
    assert (result.degrees, result.minutes) == (2, 0)


def test_dd_to_dms_lat_out_of_range():
    with pytest.raises(CoordinateError, match="out of range"):
        dd_to_dms(95.2, "lat")


def test_dd_to_dms_lon_out_of_range():
    with pytest.raises(CoordinateError, match="out of range"):
        dd_to_dms(200.0, "lon")


def test_dd_to_dms_invalid_axis():
    with pytest.raises(CoordinateError, match="axis"):
        dd_to_dms(10.0, "north")  # type: ignore[arg-type]


def test_dd_to_dms_boundary_values():
    assert dd_to_dms(90.0, "lat").hemisphere == "N"
    assert dd_to_dms(-90.0, "lat").hemisphere == "S"
    assert dd_to_dms(180.0, "lon").hemisphere == "E"
    assert dd_to_dms(-180.0, "lon").hemisphere == "W"


# --- dms_to_dd -------------------------------------------------------------


def test_dms_to_dd_basic():
    value = dms_to_dd(40, 42, 46.08, "N")
    assert value == pytest.approx(40.7128, abs=1e-4)


def test_dms_to_dd_west_is_negative():
    value = dms_to_dd(74, 0, 21.6, "W")
    assert value < 0


def test_dms_to_dd_infers_axis_from_hemisphere():
    assert dms_to_dd(40, 0, 0, "N") > 0  # no axis passed
    assert dms_to_dd(74, 0, 0, "W") < 0


def test_dms_to_dd_hemisphere_axis_mismatch_rejected():
    with pytest.raises(CoordinateError, match="expects hemisphere"):
        dms_to_dd(40, 0, 0, "E", axis="lat")


def test_dms_to_dd_invalid_hemisphere():
    with pytest.raises(CoordinateError, match="hemisphere"):
        dms_to_dd(40, 0, 0, "X")


def test_dms_to_dd_negative_degrees_rejected():
    with pytest.raises(CoordinateError, match="non-negative"):
        dms_to_dd(-40, 0, 0, "N")


def test_dms_to_dd_minutes_out_of_bounds():
    with pytest.raises(CoordinateError, match="minutes"):
        dms_to_dd(40, 60, 0, "N")


def test_dms_to_dd_seconds_out_of_bounds():
    with pytest.raises(CoordinateError, match="seconds"):
        dms_to_dd(40, 0, 60, "N")


def test_dms_to_dd_magnitude_exceeds_bound():
    with pytest.raises(CoordinateError, match="exceeds"):
        dms_to_dd(95, 0, 0, "N")


# --- parse_dms_string / dms_string_to_dd -----------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "40°42'46.08\"N",
        "40 deg 42 min 46.08 sec N",
        "40d42m46.08sN",
        "N40 42 46.08",
        "40º42'46.08\"N",
    ],
)
def test_parse_dms_string_symbol_variants(text):
    dms = parse_dms_string(text)
    assert dms.degrees == 40
    assert dms.minutes == 42
    assert dms.seconds == pytest.approx(46.08, abs=0.01)
    assert dms.hemisphere == "N"


def test_parse_dms_string_west_longitude():
    dms = parse_dms_string("74°0'21.6\"W")
    assert dms.axis == "lon"
    assert dms.hemisphere == "W"


def test_parse_dms_string_missing_hemisphere_rejected():
    with pytest.raises(CoordinateError, match="hemisphere"):
        parse_dms_string("40°42'46.08\"")


def test_parse_dms_string_garbage_rejected():
    with pytest.raises(CoordinateError, match="could not parse"):
        parse_dms_string("not a coordinate")


def test_parse_dms_string_axis_mismatch_rejected():
    with pytest.raises(CoordinateError, match="implies axis"):
        parse_dms_string("40°42'46.08\"N", axis="lon")


def test_dms_string_to_dd_end_to_end():
    value = dms_string_to_dd("40°42'46.08\"N")
    assert value == pytest.approx(40.7128, abs=1e-4)


# --- property-based round trips ---------------------------------------------


@given(st.floats(min_value=-90, max_value=90, allow_nan=False, allow_infinity=False))
def test_roundtrip_lat(value):
    dms = dd_to_dms(value, "lat", precision=6)
    back = dms_to_dd(dms.degrees, dms.minutes, dms.seconds, dms.hemisphere, axis="lat")
    assert back == pytest.approx(value, abs=1e-5)


@given(st.floats(min_value=-180, max_value=180, allow_nan=False, allow_infinity=False))
def test_roundtrip_lon(value):
    dms = dd_to_dms(value, "lon", precision=6)
    back = dms_to_dd(dms.degrees, dms.minutes, dms.seconds, dms.hemisphere, axis="lon")
    assert back == pytest.approx(value, abs=1e-5)


@given(
    degrees=st.integers(min_value=0, max_value=89),
    minutes=st.integers(min_value=0, max_value=59),
    seconds=st.floats(min_value=0, max_value=59.999999, allow_nan=False),
)
def test_roundtrip_dms_to_dd_to_dms(degrees, minutes, seconds):
    dd = dms_to_dd(degrees, minutes, seconds, "N", axis="lat")
    back = dd_to_dms(dd, "lat", precision=6)
    # allow the rollover carry to legitimately shift degrees/minutes when
    # seconds are extremely close to 60
    reconstructed = back.degrees + back.minutes / 60 + back.seconds / 3600
    original = degrees + minutes / 60 + seconds / 3600
    assert reconstructed == pytest.approx(original, abs=1e-6)
