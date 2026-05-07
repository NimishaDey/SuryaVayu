"""
Feature engineering pipeline for SuryaVayu One.

Produces the feature matrix used by the quantile LightGBM model.
Input: raw plant DataFrame (from synthetic.py or real SCADA).
Output: feature DataFrame ready for training or inference.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pvlib


# ---------------------------------------------------------------------------
# Lag and rolling features
# ---------------------------------------------------------------------------

# For day-ahead forecasting (24+ hours), only lags >= 24h are realistic at inference
# Short lags (1h, 3h, 6h) create leakage - during training they have actual values,
# but at inference for hour T+5 we don't know generation at T+4
LAG_HOURS = [24, 48, 168]  # 24h, 48h, same-time last week
ROLLING_WINDOWS = [24, 48]  # Rolling stats computed from data available at forecast time


def add_lag_features(df: pd.DataFrame, target_col: str = "generation_mw") -> pd.DataFrame:
    result = df.copy()
    for lag in LAG_HOURS:
        result[f"gen_lag_{lag}h"] = result[target_col].shift(lag)
    return result


def add_rolling_features(df: pd.DataFrame, target_col: str = "generation_mw") -> pd.DataFrame:
    result = df.copy()
    # Shift by 24h to ensure rolling stats only use data available at forecast time
    shifted = result[target_col].shift(24)
    for window in ROLLING_WINDOWS:
        result[f"gen_rolling_mean_{window}h"] = shifted.rolling(window).mean()
        result[f"gen_rolling_std_{window}h"] = shifted.rolling(window).std()
    return result


def add_ramp_features(df: pd.DataFrame, target_col: str = "generation_mw") -> pd.DataFrame:
    result = df.copy()
    # Ramps computed on 24h-lagged data to avoid leakage for day-ahead forecasting
    shifted = result[target_col].shift(24)
    result["gen_ramp_24h"] = shifted.diff(24)  # Change over last 24h (from 48h ago to 24h ago)
    result["gen_ramp_48h"] = shifted.diff(48)  # Change over last 48h
    return result


# ---------------------------------------------------------------------------
# Calendar features
# ---------------------------------------------------------------------------

def add_calendar_features(df: pd.DataFrame) -> pd.DataFrame:
    result = df.copy()
    index = pd.DatetimeIndex(result.index)
    result["hour_of_day"] = index.hour
    result["day_of_week"] = index.dayofweek
    result["day_of_year"] = index.dayofyear
    result["month"] = index.month
    result["is_weekend"] = (index.dayofweek >= 5).astype(int)
    # Cyclic encoding for hour and month
    result["hour_sin"] = np.sin(2 * np.pi * index.hour / 24)
    result["hour_cos"] = np.cos(2 * np.pi * index.hour / 24)
    result["month_sin"] = np.sin(2 * np.pi * index.month / 12)
    result["month_cos"] = np.cos(2 * np.pi * index.month / 12)
    result["doy_sin"] = np.sin(2 * np.pi * index.dayofyear / 365)
    result["doy_cos"] = np.cos(2 * np.pi * index.dayofyear / 365)
    return result


# ---------------------------------------------------------------------------
# Solar-specific physics features
# ---------------------------------------------------------------------------

def add_solar_physics_features(
    df: pd.DataFrame, latitude: float, longitude: float, elevation: float
) -> pd.DataFrame:
    result = df.copy()
    _dti = pd.DatetimeIndex(df.index)
    location = pvlib.location.Location(
        latitude=latitude, longitude=longitude, altitude=elevation, tz=str(_dti.tz or "Asia/Kolkata")
    )
    cs = location.get_clearsky(df.index, model="ineichen")
    solar_pos = location.get_solarposition(df.index)

    result["clearsky_ghi"] = np.asarray(cs["ghi"])
    result["clearsky_dni"] = np.asarray(cs["dni"])
    result["clearsky_dhi"] = np.asarray(cs["dhi"])
    result["solar_zenith"] = np.asarray(solar_pos["zenith"])
    result["solar_elevation"] = np.asarray(solar_pos["elevation"])

    if "ghi" in result.columns:
        # Clear-sky index: how much cloud is attenuating
        # Guard against division by zero at night (cs_ghi == 0)
        cs_ghi = np.asarray(cs["ghi"], dtype=float)
        ghi = np.asarray(result["ghi"], dtype=float)
        with np.errstate(divide="ignore", invalid="ignore"):
            ratio = np.where(cs_ghi > 10, np.clip(ghi / cs_ghi, 0.0, 1.2), 0.0)
        result["clearsky_index"] = ratio
        # Interaction: clear-sky index × positive solar elevation (captures sun angle + cloud jointly)
        elev_pos = np.clip(np.asarray(solar_pos["elevation"], dtype=float), 0.0, None)
        result["cs_idx_x_elevation"] = ratio * elev_pos
    return result


# ---------------------------------------------------------------------------
# Wind-specific physics features
# ---------------------------------------------------------------------------

def add_wind_physics_features(df: pd.DataFrame, capacity_mw: float) -> pd.DataFrame:
    result = df.copy()
    if "wind_speed_ms" in result.columns:
        ws = np.asarray(result["wind_speed_ms"], dtype=float)
        # Theoretical power curve fraction
        power_frac = np.where(
            ws < 3.0, 0.0,
            np.where(ws < 12.0, ((ws - 3) / 9) ** 3, np.where(ws < 25.0, 1.0, 0.0))
        )
        result["wind_power_curve_fraction"] = power_frac
        result["wind_power_curve_mw"] = power_frac * capacity_mw
        # Wind ramp
        result["wind_speed_ramp_1h"] = result["wind_speed_ms"].diff(1)
        result["wind_speed_ramp_3h"] = result["wind_speed_ms"].diff(3)
        # Cyclic wind direction
        if "wind_direction_deg" in result.columns:
            _wd = np.asarray(result["wind_direction_deg"], dtype=float)
            result["wind_dir_sin"] = np.sin(np.radians(_wd))
            result["wind_dir_cos"] = np.cos(np.radians(_wd))
        # Air density from ideal gas law — improves power curve accuracy with T/P corrections
        if "temperature_c" in result.columns and "pressure_hpa" in result.columns:
            T_K = np.asarray(result["temperature_c"], dtype=float) + 273.15
            P_Pa = np.asarray(result["pressure_hpa"], dtype=float) * 100.0
            rho = P_Pa / (287.05 * T_K)  # kg/m³
            result["air_density"] = rho
            # Wind power density (W/m²) — captures energy content better than speed alone
            result["wind_power_density"] = 0.5 * rho * ws ** 3
            # Air-density-corrected turbine output
            result["wind_power_density_adj_mw"] = power_frac * capacity_mw * (rho / 1.225)
    return result


# ---------------------------------------------------------------------------
# Metadata features (numeric embedding)
# ---------------------------------------------------------------------------

def add_metadata_features(
    df: pd.DataFrame,
    asset_type: str,
    capacity_mw: float,
    elevation: float,
    commissioning_year: int,
    latitude: float,
    longitude: float,
) -> pd.DataFrame:
    result = df.copy()
    result["capacity_mw"] = capacity_mw
    result["elevation"] = elevation
    result["asset_age_years"] = 2024 - commissioning_year
    result["is_solar"] = int(asset_type == "solar")
    result["is_wind"] = int(asset_type == "wind")
    result["latitude"] = latitude
    result["longitude"] = longitude
    # Normalised capacity utilisation (for context in shared model)
    result["gen_utilisation"] = result.get("generation_mw", pd.Series(np.nan, index=df.index)) / capacity_mw
    return result


# ---------------------------------------------------------------------------
# Full pipeline
# ---------------------------------------------------------------------------

def build_feature_matrix(
    df: pd.DataFrame,
    asset_type: str,
    capacity_mw: float,
    latitude: float,
    longitude: float,
    elevation: float,
    commissioning_year: int,
    target_col: str = "generation_mw",
) -> pd.DataFrame:
    """
    Full feature pipeline. Expects df with DatetimeIndex and raw columns.

    Returns:
        Feature matrix DataFrame. NaN rows from lag/rolling creation are kept;
        caller should drop them before training.
    """
    result = df.copy()
    result = add_lag_features(result, target_col)
    result = add_rolling_features(result, target_col)
    result = add_ramp_features(result, target_col)
    result = add_calendar_features(result)
    result = add_metadata_features(result, asset_type, capacity_mw, elevation, commissioning_year, latitude, longitude)

    if asset_type == "solar":
        result = add_solar_physics_features(result, latitude, longitude, elevation)
    elif asset_type == "wind":
        result = add_wind_physics_features(result, capacity_mw)

    return result


# ---------------------------------------------------------------------------
# Feature column selectors
# ---------------------------------------------------------------------------

SOLAR_FEATURE_COLS = [
    "ghi", "clearsky_ghi", "clearsky_dni", "clearsky_dhi", "clearsky_index", "cs_idx_x_elevation",
    "cloud_cover", "temperature_c", "pressure_hpa",
    "solar_zenith", "solar_elevation",
    "gen_lag_24h", "gen_lag_48h", "gen_lag_168h",
    "gen_rolling_mean_24h", "gen_rolling_std_24h",
    "gen_rolling_mean_48h", "gen_rolling_std_48h",
    "gen_ramp_24h", "gen_ramp_48h",
    "hour_sin", "hour_cos", "month_sin", "month_cos", "doy_sin", "doy_cos",
    "is_weekend", "capacity_mw", "elevation", "asset_age_years", "is_solar", "latitude", "longitude",
]

WIND_FEATURE_COLS = [
    "wind_speed_ms", "wind_direction_deg", "wind_dir_sin", "wind_dir_cos",
    "wind_power_curve_fraction", "wind_power_curve_mw",
    "wind_speed_ramp_1h", "wind_speed_ramp_3h",
    "air_density", "wind_power_density", "wind_power_density_adj_mw",
    "temperature_c", "pressure_hpa",
    "gen_lag_24h", "gen_lag_48h", "gen_lag_168h",
    "gen_rolling_mean_24h", "gen_rolling_std_24h",
    "gen_rolling_mean_48h", "gen_rolling_std_48h",
    "gen_ramp_24h", "gen_ramp_48h",
    "hour_sin", "hour_cos", "month_sin", "month_cos", "doy_sin", "doy_cos",
    "is_weekend", "capacity_mw", "elevation", "asset_age_years", "is_wind", "latitude", "longitude",
]


def get_feature_cols(asset_type: str) -> list[str]:
    if asset_type == "solar":
        return SOLAR_FEATURE_COLS
    return WIND_FEATURE_COLS
