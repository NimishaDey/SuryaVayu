"""
Pydantic schemas for the SuryaVayu One API.
"""

from __future__ import annotations

from typing import Optional
from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Request schemas
# ---------------------------------------------------------------------------

class SimulationFlags(BaseModel):
    """Toggles for interactive failure simulation demos."""
    remove_weather_feed: bool = Field(False, description="Null all meteorological inputs → triggers fallback")
    inject_curtailment: bool = Field(False, description="Cap generation at 65% of rated capacity")
    simulate_storm: bool = Field(False, description="Inject extreme weather (high cloud / above-cut-out wind)")
    add_sensor_anomaly: bool = Field(False, description="Corrupt ~22% of sensor readings with NaN + spike outliers")


class ForecastRequest(BaseModel):
    plant_id: str = Field(..., description="Asset identifier, e.g. SOL_01 or WND_01")
    horizon_hours: int = Field(24, ge=1, le=168, description="Forecast horizon in hours (1–168)")
    start_iso: Optional[str] = Field(
        None,
        description="ISO 8601 start datetime (timezone-aware). Defaults to next full hour from now.",
    )
    simulation: Optional[SimulationFlags] = Field(
        None, description="Optional failure simulation overrides for demo purposes"
    )


# ---------------------------------------------------------------------------
# Response schemas
# ---------------------------------------------------------------------------

class HourlyForecastPoint(BaseModel):
    timestamp: str
    p10: float
    p50: float
    p90: float


class DriverInfo(BaseModel):
    feature: str
    importance: float


class ForecastResponse(BaseModel):
    plant_id: str
    asset_type: str
    capacity_mw: float
    confidence: str  # HIGH / MEDIUM / LOW
    fallback_used: bool
    fallback_strategy: Optional[str]
    forecast: list[HourlyForecastPoint]
    top_drivers: list[DriverInfo]
    active_simulations: list[str] = Field(default_factory=list)
    simulation_warnings: list[str] = Field(default_factory=list)


class ClusterForecastResponse(BaseModel):
    cluster_id: str
    confidence: str
    forecast: list[HourlyForecastPoint]


class AssetsResponse(BaseModel):
    assets: list[dict]


class HealthResponse(BaseModel):
    status: str
    models_loaded: list[str]


class HistoryPoint(BaseModel):
    timestamp: str
    actual_mw: float


class HistoryResponse(BaseModel):
    plant_id: str
    history: list[HistoryPoint]


class MetricsResponse(BaseModel):
    plant_id: str
    mae_mw: float
    rmse_mw: float
    interval_coverage_pct: float
    n_samples: int
    simulated: bool = False
    active_simulations: list[str] = Field(default_factory=list)
