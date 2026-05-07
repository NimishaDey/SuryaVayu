"""Tests for reliability / fallback layer."""
import numpy as np
import pandas as pd
import pytest
from suryavayu.reliability.fallback import (
    check_data_quality,
    score_confidence,
    ConfidenceLevel,
    persistence_forecast,
)


def test_data_quality_ok():
    index = pd.date_range("2024-06-01", periods=24, freq="h", tz="Asia/Kolkata")
    df = pd.DataFrame(
        {"ghi": np.full(24, 400.0), "cloud_cover": np.full(24, 0.2), "temperature_c": np.full(24, 28.0)},
        index=index,
    )
    report = check_data_quality(df, "solar")
    assert report.overall_ok is True


def test_data_quality_missing_col():
    index = pd.date_range("2024-06-01", periods=24, freq="h", tz="Asia/Kolkata")
    df = pd.DataFrame({"cloud_cover": np.full(24, 0.2)}, index=index)
    report = check_data_quality(df, "solar")
    assert report.overall_ok is False
    assert "ghi" in report.missing_cols


def test_confidence_high_stable_weather():
    index = pd.date_range("2024-06-01", periods=24, freq="h", tz="Asia/Kolkata")
    df = pd.DataFrame(
        {"ghi": np.full(24, 400.0), "cloud_cover": np.full(24, 0.1), "temperature_c": np.full(24, 28.0)},
        index=index,
    )
    assert score_confidence(df, "solar") == ConfidenceLevel.HIGH


def test_confidence_low_volatile_cloud():
    index = pd.date_range("2024-06-01", periods=24, freq="h", tz="Asia/Kolkata")
    rng = np.random.default_rng(0)
    df = pd.DataFrame(
        {"ghi": np.full(24, 400.0), "cloud_cover": rng.uniform(0, 1, 24), "temperature_c": np.full(24, 28.0)},
        index=index,
    )
    level = score_confidence(df, "solar")
    assert level in (ConfidenceLevel.MEDIUM, ConfidenceLevel.LOW)


def test_persistence_forecast_length():
    history = pd.Series(np.full(48, 50.0))
    horizon = pd.date_range("2024-06-03", periods=24, freq="h", tz="Asia/Kolkata")
    result = persistence_forecast(history, horizon)
    assert len(result) == 24
    assert list(result.columns) == ["p10", "p50", "p90"]
    assert (result["p10"] >= 0).all()
