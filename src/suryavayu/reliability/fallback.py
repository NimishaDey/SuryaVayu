"""
Reliability and fallback layer for SuryaVayu One.

Responsibilities:
1. Data quality gate — detect missing or abnormal inputs.
2. Confidence scoring — label forecast as HIGH / MEDIUM / LOW.
3. Fallback engine — produce baseline forecast when confidence is LOW or data is missing.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Optional

import numpy as np
import pandas as pd
import pvlib


# ---------------------------------------------------------------------------
# Confidence levels
# ---------------------------------------------------------------------------

class ConfidenceLevel(str, Enum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


# ---------------------------------------------------------------------------
# Data quality gate
# ---------------------------------------------------------------------------

SOLAR_REQUIRED_COLS = ["ghi", "cloud_cover", "temperature_c"]
WIND_REQUIRED_COLS = ["wind_speed_ms", "wind_direction_deg", "temperature_c"]


@dataclass
class DataQualityReport:
    missing_cols: list[str]
    null_fraction: dict[str, float]
    out_of_range: dict[str, int]
    overall_ok: bool

    @property
    def worst_null_fraction(self) -> float:
        if not self.null_fraction:
            return 0.0
        return max(self.null_fraction.values())


def check_data_quality(df: pd.DataFrame, asset_type: str) -> DataQualityReport:
    """
    Check that required columns are present, non-null, and within plausible ranges.
    """
    required = SOLAR_REQUIRED_COLS if asset_type == "solar" else WIND_REQUIRED_COLS
    missing = [c for c in required if c not in df.columns]

    null_fraction: dict[str, float] = {}
    out_of_range: dict[str, int] = {}

    for col in required:
        if col not in df.columns:
            continue
        series = df[col]
        null_fraction[col] = float(series.isna().mean())

        if col == "ghi":
            out_of_range[col] = int((series.dropna() < 0).sum())
        elif col == "wind_speed_ms":
            out_of_range[col] = int(((series.dropna() < 0) | (series.dropna() > 50)).sum())
        elif col == "cloud_cover":
            out_of_range[col] = int(((series.dropna() < 0) | (series.dropna() > 1)).sum())

    overall_ok = (
        len(missing) == 0
        and all(v < 0.10 for v in null_fraction.values())
        and all(v == 0 for v in out_of_range.values())
    )
    return DataQualityReport(missing, null_fraction, out_of_range, overall_ok)


# ---------------------------------------------------------------------------
# Confidence scoring
# ---------------------------------------------------------------------------

def score_confidence(
    df: pd.DataFrame,
    asset_type: str,
    dq_report: Optional[DataQualityReport] = None,
) -> ConfidenceLevel:
    """
    Assign a confidence level to the forecast based on data quality and weather stability.

    Rules:
    - LOW if data quality check fails
    - LOW if weather is highly volatile (solar: cloud variability >0.4 std;
      wind: wind speed std > 5 m/s over the horizon)
    - MEDIUM if moderate volatility or mild data issues
    - HIGH otherwise
    """
    if dq_report is None:
        dq_report = check_data_quality(df, asset_type)

    if not dq_report.overall_ok:
        if len(dq_report.missing_cols) > 0 or dq_report.worst_null_fraction > 0.20:
            return ConfidenceLevel.LOW
        return ConfidenceLevel.MEDIUM

    if asset_type == "solar" and "cloud_cover" in df.columns:
        cloud_std = df["cloud_cover"].std()
        if cloud_std > 0.35:
            return ConfidenceLevel.MEDIUM if cloud_std < 0.50 else ConfidenceLevel.LOW

    if asset_type == "wind" and "wind_speed_ms" in df.columns:
        ws_std = df["wind_speed_ms"].std()
        if ws_std > 4.0:
            return ConfidenceLevel.MEDIUM if ws_std < 6.0 else ConfidenceLevel.LOW

    return ConfidenceLevel.HIGH


# ---------------------------------------------------------------------------
# Fallback engine
# ---------------------------------------------------------------------------

def persistence_forecast(
    history: pd.Series,
    horizon_index: pd.DatetimeIndex,
    lookback_hours: int = 24,
) -> pd.DataFrame:
    """
    Persistence baseline: repeat the last `lookback_hours` window.

    Returns DataFrame with p10/p50/p90 (narrow bands around persistence).
    """
    window = np.asarray(history.tail(lookback_hours), dtype=float)
    reps = int(np.ceil(len(horizon_index) / len(window)))
    tiled = np.tile(window, reps)[: len(horizon_index)]

    noise_band = np.clip(0.05 * tiled, 0.5, None)  # 5% band minimum 0.5 MW
    return pd.DataFrame(
        {
            "p10": np.clip(tiled - noise_band, 0, None),
            "p50": np.clip(tiled, 0, None),
            "p90": tiled + noise_band,
        },
        index=horizon_index,
    )


def clearsky_solar_baseline(
    horizon_index: pd.DatetimeIndex,
    latitude: float,
    longitude: float,
    elevation: float,
    capacity_mw: float,
    efficiency: float = 0.80,
) -> pd.DataFrame:
    """
    Clear-sky-based solar baseline: assumes clear sky with efficiency derating.
    """
    location = pvlib.location.Location(
        latitude=latitude, longitude=longitude, altitude=elevation, tz=str(horizon_index.tz or "Asia/Kolkata")
    )
    cs = location.get_clearsky(horizon_index, model="ineichen")
    p50 = np.clip(np.asarray(cs["ghi"], dtype=float) / 1000.0 * capacity_mw * efficiency, 0, capacity_mw)

    band = 0.15 * p50
    return pd.DataFrame(
        {"p10": np.clip(p50 - band, 0, None), "p50": p50, "p90": p50 + band},
        index=horizon_index,
    )


def wind_powercurve_baseline(
    horizon_index: pd.DatetimeIndex,
    wind_speed_forecast: pd.Series,
    capacity_mw: float,
) -> pd.DataFrame:
    """
    Wind power-curve-only baseline using forecast wind speed.
    """
    ws = np.asarray(wind_speed_forecast.reindex(horizon_index).ffill(), dtype=float)
    power_frac = np.where(
        ws < 3.0, 0.0,
        np.where(ws < 12.0, ((ws - 3) / 9) ** 3, np.where(ws < 25.0, 1.0, 0.0))
    )
    p50 = power_frac * capacity_mw
    band = 0.15 * p50
    return pd.DataFrame(
        {"p10": np.clip(p50 - band, 0, None), "p50": p50, "p90": p50 + band},
        index=horizon_index,
    )


def get_fallback_forecast(
    asset_type: str,
    horizon_index: pd.DatetimeIndex,
    capacity_mw: float,
    latitude: float,
    longitude: float,
    elevation: float,
    history: Optional[pd.Series] = None,
    wind_speed_forecast: Optional[pd.Series] = None,
    strategy: str = "auto",
) -> tuple[pd.DataFrame, str]:
    """
    Choose and compute the most appropriate fallback forecast.

    Strategy resolution:
    - "auto":
        - solar → clearsky baseline if available, else persistence
        - wind → powercurve baseline if wind_speed_forecast provided, else persistence
    - "persistence": always use persistence
    - "clearsky": solar clearsky (solar only)
    - "powercurve": wind power curve (wind only)

    Returns:
        (forecast_df, strategy_used_label)
    """
    if strategy == "auto":
        if asset_type == "solar":
            strategy = "clearsky"
        elif asset_type == "wind" and wind_speed_forecast is not None:
            strategy = "powercurve"
        else:
            strategy = "persistence"

    if strategy == "clearsky" and asset_type == "solar":
        return clearsky_solar_baseline(horizon_index, latitude, longitude, elevation, capacity_mw), "clearsky"

    if strategy == "powercurve" and asset_type == "wind" and wind_speed_forecast is not None:
        return wind_powercurve_baseline(horizon_index, wind_speed_forecast, capacity_mw), "powercurve"

    if history is not None:
        return persistence_forecast(history, horizon_index), "persistence"

    # Last resort: flat zero (should rarely happen)
    flat = pd.DataFrame({"p10": 0.0, "p50": 0.0, "p90": 0.0}, index=horizon_index)
    return flat, "zero"
