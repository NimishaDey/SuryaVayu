"""Tests for synthetic data generator."""
import pandas as pd
from suryavayu.ingestion.synthetic import generate_all, ALL_ASSETS


def test_generate_all_returns_all_assets():
    datasets = generate_all(seed=42)
    expected_ids = {a["plant_id"] for a in ALL_ASSETS}
    assert set(datasets.keys()) == expected_ids


def test_solar_generation_non_negative():
    datasets = generate_all(seed=42)
    for pid in ["SOL_01", "SOL_02", "SOL_03"]:
        assert (datasets[pid]["generation_mw"] >= 0).all(), f"{pid} has negative generation"


def test_wind_generation_within_capacity():
    datasets = generate_all(seed=42)
    from suryavayu.ingestion.synthetic import ALL_ASSETS
    capacity_map = {a["plant_id"]: a["capacity_mw"] for a in ALL_ASSETS}
    for pid in ["WND_01", "WND_02"]:
        df = datasets[pid]
        assert (df["generation_mw"] <= capacity_map[pid] + 1e-6).all()


def test_index_is_datetime_with_tz():
    datasets = generate_all(seed=42)
    for df in datasets.values():
        assert isinstance(df.index, pd.DatetimeIndex)
        assert df.index.tz is not None
