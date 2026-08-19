"""Pydantic request/response models for the Geodex API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Axis = Literal["lat", "lon"]


class DDToDMSRequest(BaseModel):
    value: float = Field(..., description="Signed decimal degrees, e.g. -74.0060")
    axis: Axis = Field(..., description="'lat' (-90..90) or 'lon' (-180..180)")
    precision: int = Field(4, ge=0, le=9, description="Decimal places for seconds")


class DMSResponse(BaseModel):
    degrees: int
    minutes: int
    seconds: float
    hemisphere: str
    axis: Axis
    formatted: str


class DMSToDDRequest(BaseModel):
    degrees: int = Field(..., ge=0, description="Non-negative degrees")
    minutes: int = Field(..., ge=0, lt=60)
    seconds: float = Field(..., ge=0, lt=60)
    hemisphere: str = Field(..., description="One of N, S, E, W")
    axis: Axis | None = Field(
        None, description="Optional; inferred from hemisphere if omitted"
    )
    precision: int = Field(8, ge=0, le=12, description="Decimal places for the result")


class DDResponse(BaseModel):
    value: float
    axis: Axis


class DMSStringToDDRequest(BaseModel):
    text: str = Field(
        ..., description="DMS string in any common style, e.g. 40°42'46.08\"N"
    )
    axis: Axis | None = Field(
        None, description="Optional expected axis, validated against the hemisphere letter"
    )
    precision: int = Field(8, ge=0, le=12)


class PairRequest(BaseModel):
    """Convenience endpoint: convert a full lat/lon pair in one call."""

    lat: float = Field(..., ge=-90, le=90)
    lon: float = Field(..., ge=-180, le=180)
    precision: int = Field(4, ge=0, le=9)


class PairResponse(BaseModel):
    lat: DMSResponse
    lon: DMSResponse


class PairDMSRequest(BaseModel):
    """Convenience endpoint: convert a full lat/lon pair, each given as
    separate degrees/minutes/seconds/hemisphere fields, in one call."""

    lat_degrees: int = Field(..., ge=0, le=90)
    lat_minutes: int = Field(..., ge=0, lt=60)
    lat_seconds: float = Field(..., ge=0, lt=60)
    lat_hemisphere: Literal["N", "S"]

    lon_degrees: int = Field(..., ge=0, le=180)
    lon_minutes: int = Field(..., ge=0, lt=60)
    lon_seconds: float = Field(..., ge=0, lt=60)
    lon_hemisphere: Literal["E", "W"]

    precision: int = Field(8, ge=0, le=12)


class PairDDResponse(BaseModel):
    lat: DDResponse
    lon: DDResponse


class ErrorResponse(BaseModel):
    detail: str
