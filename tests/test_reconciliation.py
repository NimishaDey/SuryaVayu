"""Tests for reconciliation layer."""
import numpy as np
import pandas as pd
import pytest
from suryavayu.reconciliation.hierarchy import aggregate_to_cluster, reconcile_bottom_up


def make_plant_forecast(p50_val: float, n: int = 24) -> pd.DataFrame:
    index = pd.date_range("2024-06-01", periods=n, freq="h", tz="Asia/Kolkata")
    return pd.DataFrame(
        {"p10": p50_val * 0.8, "p50": p50_val, "p90": p50_val * 1.2},
        index=index,
    )


def test_cluster_p50_equals_sum_of_plants():
    plant_forecasts = {
        "SOL_01": make_plant_forecast(50.0),
        "SOL_02": make_plant_forecast(30.0),
        "SOL_03": make_plant_forecast(40.0),
    }
    cluster_map = {"SOL_01": "SOLAR_KA", "SOL_02": "SOLAR_KA", "SOL_03": "SOLAR_KA"}
    clusters = aggregate_to_cluster(plant_forecasts, cluster_map)

    expected_p50 = 50.0 + 30.0 + 40.0
    assert np.allclose(clusters["SOLAR_KA"]["p50"].values, expected_p50)


def test_reconcile_preserves_cluster_total():
    plant_forecasts = {
        "WND_01": make_plant_forecast(60.0),
        "WND_02": make_plant_forecast(40.0),
    }
    cluster_map = {"WND_01": "WIND_KA", "WND_02": "WIND_KA"}
    cluster_forecasts = aggregate_to_cluster(plant_forecasts, cluster_map)

    recon_plants, recon_clusters = reconcile_bottom_up(plant_forecasts, cluster_forecasts, cluster_map)

    # After reconciliation, sum of plants should equal cluster total
    plant_sum_p50 = recon_plants["WND_01"]["p50"] + recon_plants["WND_02"]["p50"]
    assert np.allclose(plant_sum_p50.values, recon_clusters["WIND_KA"]["p50"].values, atol=1e-6)
