"""Tests for physics guardrails."""
import numpy as np
import pandas as pd
import pytest
from suryavayu.physics.guardrails import apply_guardrails


def make_forecast_df(n: int = 48) -> pd.DataFrame:
    index = pd.date_range("2024-06-01", periods=n, freq="h", tz="Asia/Kolkata")
    return pd.DataFrame(
        {"p10": np.full(n, 50.0), "p50": np.full(n, 80.0), "p90": np.full(n, 110.0)},
        index=index,
    )


def test_solar_no_negative():
    df = make_forecast_df()
    result = apply_guardrails(df, "solar", capacity_mw=100.0, latitude=14.1, longitude=77.3, elevation=650)
    assert (result["p10"] >= 0).all()
    assert (result["p50"] >= 0).all()
    assert (result["p90"] >= 0).all()


def test_solar_night_zero():
    df = make_forecast_df()
    result = apply_guardrails(df, "solar", capacity_mw=100.0, latitude=14.1, longitude=77.3, elevation=650)
    # Night hours (e.g. hour=0 UTC+5:30 → 18:30 UTC previous day → zenith > 90)
    midnight_rows = result[result.index.hour == 0]
    assert (midnight_rows["p50"] == 0.0).all()


def test_wind_clipped_to_capacity():
    df = make_forecast_df()
    df["p90"] = 200.0  # exceeds capacity
    result = apply_guardrails(df, "wind", capacity_mw=100.0, latitude=14.23, longitude=76.40, elevation=780)
    assert (result["p90"] <= 100.0).all()


def test_wind_no_negative():
    df = make_forecast_df()
    df["p10"] = -5.0
    result = apply_guardrails(df, "wind", capacity_mw=100.0, latitude=14.23, longitude=76.40, elevation=780)
    assert (result["p10"] >= 0).all()
