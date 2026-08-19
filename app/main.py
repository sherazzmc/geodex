"""
Geodex API -- deterministic Decimal Degrees <-> Degrees/Minutes/Seconds
coordinate conversion.

No LLM involved: coordinate conversion is arithmetic, so every endpoint
here is a thin wrapper around pure functions in app/convert.py. This
keeps results exact, fast, and free to call.

Run locally:
    uvicorn app.main:app --reload

Docs:
    http://localhost:8000/docs
"""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from starlette.middleware.httpsredirect import HTTPSRedirectMiddleware

from app.convert import CoordinateError, dd_to_dms, dms_string_to_dd, dms_to_dd
from app.schemas import (
    DDResponse,
    DDToDMSRequest,
    DMSResponse,
    DMSStringToDDRequest,
    DMSToDDRequest,
    ErrorResponse,
    PairDDResponse,
    PairDMSRequest,
    PairRequest,
    PairResponse,
)

app = FastAPI(
    title="Geodex",
    description="Deterministic DD <-> DMS coordinate conversion API.",
    version="1.0.0",
)

# On Cloud Run / Fly.io / Railway, HTTPS is already terminated by the
# platform's own edge proxy -- this container only ever sees plain HTTP
# from that proxy, which is normal and secure. This middleware is an
# optional extra: set FORCE_HTTPS=1 to have the app itself redirect any
# request it sees as non-HTTPS (via the X-Forwarded-Proto header set by
# --proxy-headers below) to https://. Off by default so local `uvicorn
# --reload` over plain http keeps working without extra flags.
if os.environ.get("FORCE_HTTPS") == "1":
    app.add_middleware(HTTPSRedirectMiddleware)

_STATIC_DIR = Path(__file__).parent / "static"


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def index() -> str:
    """Serves the single-page UI. A plain static file, no templating --
    the page talks to the JSON API below via fetch()."""
    return (_STATIC_DIR / "index.html").read_text(encoding="utf-8")


def _to_dms_response(dms) -> DMSResponse:
    return DMSResponse(
        degrees=dms.degrees,
        minutes=dms.minutes,
        seconds=dms.seconds,
        hemisphere=dms.hemisphere,
        axis=dms.axis,
        formatted=dms.formatted(),
    )


@app.get("/healthz", tags=["meta"])
def healthz() -> dict:
    """Liveness check. Does not touch any external service."""
    return {"status": "ok"}


@app.post(
    "/dd-to-dms",
    response_model=DMSResponse,
    responses={400: {"model": ErrorResponse}},
    tags=["convert"],
)
def dd_to_dms_endpoint(req: DDToDMSRequest) -> DMSResponse:
    try:
        result = dd_to_dms(req.value, req.axis, precision=req.precision)
    except CoordinateError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _to_dms_response(result)


@app.post(
    "/dms-to-dd",
    response_model=DDResponse,
    responses={400: {"model": ErrorResponse}},
    tags=["convert"],
)
def dms_to_dd_endpoint(req: DMSToDDRequest) -> DDResponse:
    try:
        value = dms_to_dd(
            req.degrees,
            req.minutes,
            req.seconds,
            req.hemisphere,
            axis=req.axis,
            precision=req.precision,
        )
    except CoordinateError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    axis = req.axis or ("lat" if req.hemisphere.upper() in ("N", "S") else "lon")
    return DDResponse(value=value, axis=axis)


@app.post(
    "/dms-string-to-dd",
    response_model=DDResponse,
    responses={400: {"model": ErrorResponse}},
    tags=["convert"],
)
def dms_string_to_dd_endpoint(req: DMSStringToDDRequest) -> DDResponse:
    """Parse a free-form DMS string (various degree/minute/second symbol
    styles) and return signed decimal degrees. Still fully deterministic --
    this is regex parsing, not an LLM."""
    try:
        value = dms_string_to_dd(req.text, axis=req.axis)
    except CoordinateError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    axis = req.axis
    if axis is None:
        # re-derive for the response without re-raising on mismatch
        from app.convert import parse_dms_string

        axis = parse_dms_string(req.text).axis
    return DDResponse(value=value, axis=axis)


@app.post(
    "/pair/dd-to-dms",
    response_model=PairResponse,
    responses={400: {"model": ErrorResponse}},
    tags=["convert"],
)
def pair_dd_to_dms_endpoint(req: PairRequest) -> PairResponse:
    """Convenience endpoint: convert a full (lat, lon) pair in one call."""
    try:
        lat = dd_to_dms(req.lat, "lat", precision=req.precision)
        lon = dd_to_dms(req.lon, "lon", precision=req.precision)
    except CoordinateError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return PairResponse(lat=_to_dms_response(lat), lon=_to_dms_response(lon))


@app.post(
    "/pair/dms-to-dd",
    response_model=PairDDResponse,
    responses={400: {"model": ErrorResponse}},
    tags=["convert"],
)
def pair_dms_to_dd_endpoint(req: PairDMSRequest) -> PairDDResponse:
    """Convenience endpoint: convert a full (lat, lon) pair -- each given
    as separate degrees/minutes/seconds/hemisphere fields -- in one call."""
    try:
        lat_value = dms_to_dd(
            req.lat_degrees, req.lat_minutes, req.lat_seconds, req.lat_hemisphere,
            axis="lat", precision=req.precision,
        )
        lon_value = dms_to_dd(
            req.lon_degrees, req.lon_minutes, req.lon_seconds, req.lon_hemisphere,
            axis="lon", precision=req.precision,
        )
    except CoordinateError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return PairDDResponse(
        lat=DDResponse(value=lat_value, axis="lat"),
        lon=DDResponse(value=lon_value, axis="lon"),
    )


@app.exception_handler(CoordinateError)
def coordinate_error_handler(_request, exc: CoordinateError) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": str(exc)})
