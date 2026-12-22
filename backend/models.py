"""Public API contracts. Distances and elevation are in meters, time in seconds."""

import math
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.candidates import Ride
from backend.geography import EARTH_M


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    current_lon: float = Field(ge=-180, le=180, examples=[13.405])
    current_lat: float = Field(ge=-90, le=90, examples=[52.52])
    start_radius_m: float = Field(default=10000, ge=0, le=math.pi * EARTH_M,
                                  description="Maximum straight-line distance to the actual ride start only.")
    distance_m: float = Field(default=30000, gt=0, le=6_000_000,
                              description="Target cycling distance excluding travel to the start.")
    loop: bool = Field(default=True, description="False permits both closed and open rides.")
    traffic: Literal["very low", "low", "moderate", "unrestricted"] = "low"
    difficulty: Literal["easy", "moderate", "hard", "very hard", "no preference"] = "no preference"
    mode: Literal["quick", "standard", "thorough"] = "quick"
    seed: int | None = None

    @field_validator("mode", mode="before")
    @classmethod
    def normalize_mode(cls, value):
        return value.lower() if isinstance(value, str) else value

    def ride(self, count: int) -> Ride:
        return Ride((self.current_lon, self.current_lat), self.start_radius_m,
                    self.distance_m, self.loop, count, self.seed)


class SearchStatus(BaseModel):
    id: UUID
    status: Literal["queued", "running", "cancelling", "cancelled", "completed", "partial", "failed"]
    phase: Literal["queued", "initial", "refine", "fresh", "done"]
    requests_used: int
    request_budget: int
    message: str | None = None


class LineString(BaseModel):
    type: Literal["LineString"]
    coordinates: list[tuple[float, float] | tuple[float, float, float]]


class Terrain(BaseModel):
    density_ft_per_mile: float | None
    severity: float | None
    K: float | None = Field(description="Intrinsic terrain difficulty from 0 to 1 when known.")
    method: str
    elevation_available: bool
    steepness_used: bool


class Scores(BaseModel):
    J: float
    desirability: float
    penalties: dict[str, float] = Field(description="E distance, T traffic proxy, S surface, B retracing, Q difficulty mismatch")
    weights: dict[str, float]
    terrain: Terrain
    coverage: dict[str, float]
    surface_m: dict[str, float]
    warnings: list[str]


class Turn(BaseModel):
    instruction: str
    road: str
    distance_m: float = Field(ge=0, allow_inf_nan=False)


class Location(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180)
    latitude: float = Field(ge=-90, le=90)


class Route(BaseModel):
    steps: list[Turn] = Field(default_factory=list)
    towns: list[str] = Field(default_factory=list)
    towns_complete: bool = False
    candidate_id: int
    geometry: LineString
    actual_start: tuple[float, float]
    start_distance_m: float
    distance_m: float
    duration_s: float | None
    ascent_m: float | None
    descent_m: float | None
    scoring: Scores
    warnings: list[str]


class Results(BaseModel):
    search: SearchStatus
    routes: list[Route]
    generated: int
    feasible: int
    near_duplicates: int
    rejection_reasons: dict[str, int]
    warnings: list[str]


class PlaceQuery(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    query: str = Field(min_length=1, max_length=300)


class Place(BaseModel):
    label: str
    longitude: float = Field(ge=-180, le=180)
    latitude: float = Field(ge=-90, le=90)


class Places(BaseModel):
    places: list[Place]
    geocoding_requests: int
