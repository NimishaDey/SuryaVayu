"""
Interactive failure simulation for SuryaVayu One.

Provides two functions called by the forecast endpoint:
  - apply_simulation()  — mutates the inference DataFrame BEFORE QC/confidence scoring
  - apply_curtailment() — post-processes the forecast DataFrame AFTER model inference
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
import pandas as pd

if TYPE_CHECKING:
    from suryavayu.api.schemas import SimulationFlags


def apply_simulation(
    df: pd.DataFrame,
    asset_type: str,
    flags: "SimulationFlags",
) -> tuple[pd.DataFrame, list[str], list[str]]:
    """
    Apply simulation perturbations to the inference DataFrame.

    Perturbations are injected BEFORE data quality checks so that the
    confidence / fallback pipeline reacts exactly as it would in real failures.

    Returns:
        perturbed_df       — copy of df with injected faults
        active_simulations — list of flag names that were activated
        warnings           — human-readable warning strings for the UI
    """
    df = df.copy()
    active: list[str] = []
    warnings: list[str] = []

    # ── 1. Remove weather feed ────────────────────────────────────────────
    if flags.remove_weather_feed:
        cols = (
            ["ghi", "cloud_cover", "temperature_c"]
            if asset_type == "solar"
            else ["wind_speed_ms", "wind_direction_deg", "temperature_c"]
        )
        for col in cols:
            if col in df.columns:
                df[col] = np.nan
        active.append("remove_weather_feed")
        warnings.append(
            "Weather feed severed — all meteorological inputs nulled. "
            "Data quality gate triggered; fallback model now active."
        )

    # ── 2. Simulate storm ─────────────────────────────────────────────────
    if flags.simulate_storm:
        rng = np.random.default_rng(seed=7)
        if asset_type == "solar":
            # Near-total cloud cover + near-zero GHI
            if "cloud_cover" in df.columns:
                df["cloud_cover"] = np.clip(
                    0.93 + rng.normal(0, 0.04, len(df)), 0.80, 1.0
                )
            if "ghi" in df.columns:
                df["ghi"] = np.clip(
                    df["ghi"] * rng.uniform(0.0, 0.06, len(df)), 0, None
                )
        else:
            # Above turbine cut-out speed (~25 m/s) → zero generation
            if "wind_speed_ms" in df.columns:
                df["wind_speed_ms"] = (
                    27.0 + rng.normal(0, 2.5, len(df))
                ).clip(0, 50)
        active.append("simulate_storm")
        warnings.append(
            "Storm conditions simulated — extreme weather pattern injected. "
            "Expect LOW confidence and maximum uncertainty bands."
        )

    # ── 3. Add sensor anomaly ─────────────────────────────────────────────
    if flags.add_sensor_anomaly:
        rng = np.random.default_rng(seed=99)
        key_col = "ghi" if asset_type == "solar" else "wind_speed_ms"
        if key_col in df.columns:
            # ~22% random drop-outs
            null_mask = rng.random(len(df)) < 0.22
            df.loc[null_mask, key_col] = np.nan
            # ~5% spike outliers (3× max)
            valid_max = float(df[key_col].max()) if df[key_col].notna().any() else 1.0
            spike_mask = rng.random(len(df)) < 0.05
            df.loc[spike_mask, key_col] = valid_max * 3.0
        active.append("add_sensor_anomaly")
        warnings.append(
            "Sensor anomaly injected — 22% of readings corrupted with drop-outs "
            "and 5% spike outliers. Confidence score degraded."
        )

    return df, active, warnings


def apply_curtailment(
    forecast_df: pd.DataFrame,
    capacity_mw: float,
    curtailment_fraction: float = 0.35,
) -> tuple[pd.DataFrame, str]:
    """
    Cap forecast output to simulate a grid-operator curtailment order.

    Applies AFTER model inference so the model still sees normal inputs
    but the dispatchable output is restricted.

    Returns:
        curtailed_df  — forecast with capped generation
        warning       — human-readable warning string for the UI
    """
    df = forecast_df.copy()
    hard_cap = capacity_mw * (1.0 - curtailment_fraction)

    df["p50"] = np.clip(df["p50"], 0.0, hard_cap)
    df["p10"] = np.clip(df["p10"], 0.0, hard_cap)
    # p90 gets a small headroom (5%) above the cap to model regulatory uncertainty
    df["p90"] = np.clip(df["p90"], 0.0, hard_cap * 1.05)

    warning = (
        f"Curtailment active — generation hard-capped at "
        f"{int(curtailment_fraction * 100)}% below rated capacity "
        f"({hard_cap:.1f} MW). Grid operator constraint applied."
    )
    return df, warning
