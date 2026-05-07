"""
Physics guardrails for SuryaVayu One.

Enforces:
- Solar: clip P90 to clear-sky practical limit, zero generation at night
- Wind: clip to turbine power-curve envelope (rated capacity)
- Both: clip negatives to 0
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pvlib


def clearsky_cap(
    forecasts: pd.DataFrame,
    latitude: float,
    longitude: float,
    elevation: float,
    capacity_mw: float,
    efficiency: float = 0.85,
) -> pd.DataFrame:
    """
    Clip solar forecasts using physics-based limits.

    - P10, P50: clipped to clear-sky practical limit (conservative/expected)
    - P90: clipped to installed capacity (optimistic scenario allows for it)

    Args:
        forecasts: DataFrame with index=DatetimeIndex (timezone-aware), columns p10/p50/p90.
        latitude, longitude, elevation: site coordinates.
        capacity_mw: installed capacity.
        efficiency: derating factor (temperature, soiling, etc.).

    Returns:
        DataFrame with same columns, clipped.
    """
    _dti = pd.DatetimeIndex(forecasts.index)
    location = pvlib.location.Location(
        latitude=latitude, longitude=longitude, altitude=elevation, tz=str(_dti.tz or "Asia/Kolkata")
    )
    cs = location.get_clearsky(_dti, model="ineichen")
    clearsky_cap_arr = (np.asarray(cs["ghi"], dtype=float) / 1000.0) * capacity_mw * efficiency

    result = forecasts.copy()
    # P10 and P50: clip to clearsky limit (expected/conservative)
    for col in ["p10", "p50"]:
        if col in result.columns:
            result[col] = np.clip(np.asarray(result[col], dtype=float), 0.0, clearsky_cap_arr)
    # P90: clip to capacity only (optimistic scenario)
    if "p90" in result.columns:
        result["p90"] = np.clip(np.asarray(result["p90"], dtype=float), 0.0, capacity_mw)
    return result


def night_zero(forecasts: pd.DataFrame, latitude: float, longitude: float) -> pd.DataFrame:
    """
    Force solar forecast to zero during night-time hours.

    Night is defined as solar zenith angle >= 90 degrees.
    """
    _dti = pd.DatetimeIndex(forecasts.index)
    location = pvlib.location.Location(latitude=latitude, longitude=longitude, tz=str(_dti.tz or "Asia/Kolkata"))
    solar_pos = location.get_solarposition(_dti)
    is_night = np.asarray(solar_pos["zenith"], dtype=float) >= 90.0

    result = forecasts.copy()
    for col in ["p10", "p50", "p90"]:
        if col in result.columns:
            result.loc[is_night, col] = 0.0
    return result


def wind_power_curve_clip(forecasts: pd.DataFrame, capacity_mw: float) -> pd.DataFrame:
    """
    Clip wind forecasts to [0, capacity_mw]. 
    
    Power curve hard ceiling: output cannot exceed rated capacity.
    """
    result = forecasts.copy()
    for col in ["p10", "p50", "p90"]:
        if col in result.columns:
            result[col] = np.clip(np.asarray(result[col], dtype=float), 0.0, capacity_mw)
    return result


def apply_guardrails(
    forecasts: pd.DataFrame,
    asset_type: str,
    capacity_mw: float,
    latitude: float,
    longitude: float,
    elevation: float = 0.0,
) -> pd.DataFrame:
    """
    Apply all physics guardrails appropriate for the asset type.

    Args:
        forecasts: DataFrame with DatetimeIndex and p10/p50/p90 columns.
        asset_type: "solar" or "wind".
        capacity_mw: installed capacity in MW.
        latitude, longitude, elevation: site metadata.

    Returns:
        Guardrail-applied forecasts.
    """
    result = forecasts.copy()

    if asset_type == "solar":
        result = clearsky_cap(result, latitude, longitude, elevation, capacity_mw)
        result = night_zero(result, latitude, longitude)
    elif asset_type == "wind":
        result = wind_power_curve_clip(result, capacity_mw)

    # Universal: no negative generation
    for col in ["p10", "p50", "p90"]:
        if col in result.columns:
            result[col] = np.clip(np.asarray(result[col], dtype=float), 0.0, None)

    return result
