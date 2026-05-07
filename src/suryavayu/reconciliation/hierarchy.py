"""
Hierarchical reconciliation for SuryaVayu One.

Aggregates plant-level P10/P50/P90 forecasts to cluster level and ensures
that the summed plant forecasts are consistent with the cluster-level totals.

Clusters are defined by asset_type grouping (can be extended to geographic zones).

Reconciliation strategy: OLS (Ordinary Least Squares) bottom-up.
- Plant forecasts are summed to cluster level.
- If cluster-level model exists, reconcile via proportional scaling.
- If not, sum is authoritative.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


# ---------------------------------------------------------------------------
# Default cluster definitions (plant_id → cluster_id)
# ---------------------------------------------------------------------------

DEFAULT_CLUSTER_MAP: dict[str, str] = {
    "SOL_01": "SOLAR_CLUSTER_KA",
    "SOL_02": "SOLAR_CLUSTER_KA",
    "SOL_03": "SOLAR_CLUSTER_KA",
    "WND_01": "WIND_CLUSTER_KA",
    "WND_02": "WIND_CLUSTER_KA",
}


# ---------------------------------------------------------------------------
# Aggregation
# ---------------------------------------------------------------------------

def aggregate_to_cluster(
    plant_forecasts: dict[str, pd.DataFrame],
    cluster_map: dict[str, str] | None = None,
) -> dict[str, pd.DataFrame]:
    """
    Sum plant-level P10/P50/P90 forecasts to cluster level.

    For uncertainty bands:
    - P50 cluster = sum of P50 plants (expected value is additive)
    - P10 cluster = sum of P10 plants (conservative lower bound)
    - P90 cluster = sum of P90 plants (conservative upper bound)

    Note: This is a simplification. A more rigorous approach would account for
    correlation between plant forecasts; however, for uncorrelated assets the
    variance (and thus the interval) grows approximately as sqrt(N), which would
    actually *tighten* the band. The conservative sum-of-bounds approach is used
    here for operational safety (never understate uncertainty).

    Args:
        plant_forecasts: plant_id → DataFrame with p10/p50/p90 columns.
        cluster_map: plant_id → cluster_id mapping.

    Returns:
        cluster_id → DataFrame with p10/p50/p90 aggregated.
    """
    if cluster_map is None:
        cluster_map = DEFAULT_CLUSTER_MAP

    clusters: dict[str, list[pd.DataFrame]] = {}
    for plant_id, df in plant_forecasts.items():
        cluster_id = cluster_map.get(plant_id, f"CLUSTER_{plant_id}")
        clusters.setdefault(cluster_id, []).append(df)

    cluster_forecasts: dict[str, pd.DataFrame] = {}
    for cluster_id, dfs in clusters.items():
        result = pd.DataFrame(index=dfs[0].index)
        for q in ["p10", "p50", "p90"]:
            result[q] = sum(df[q] for df in dfs)
        cluster_forecasts[cluster_id] = result

    return cluster_forecasts


# ---------------------------------------------------------------------------
# OLS reconciliation (bottom-up with proportional correction)
# ---------------------------------------------------------------------------

def reconcile_bottom_up(
    plant_forecasts: dict[str, pd.DataFrame],
    cluster_forecasts: dict[str, pd.DataFrame],
    cluster_map: dict[str, str] | None = None,
) -> tuple[dict[str, pd.DataFrame], dict[str, pd.DataFrame]]:
    """
    Reconcile plant-level forecasts with cluster-level totals.

    If no independent cluster-level model exists, the aggregated sum IS the
    cluster forecast (pure bottom-up reconciliation — always consistent).

    If independent cluster-level forecasts are provided, we proportionally
    scale plant forecasts so they sum exactly to the cluster total.

    Args:
        plant_forecasts: plant_id → p10/p50/p90 DataFrame.
        cluster_forecasts: cluster_id → p10/p50/p90 DataFrame (from independent model or aggregation).
        cluster_map: plant_id → cluster_id.

    Returns:
        (reconciled_plant_forecasts, reconciled_cluster_forecasts) — both internally consistent.
    """
    if cluster_map is None:
        cluster_map = DEFAULT_CLUSTER_MAP

    # Build reverse map: cluster_id → list of plant_ids
    cluster_to_plants: dict[str, list[str]] = {}
    for plant_id, cluster_id in cluster_map.items():
        if plant_id in plant_forecasts:
            cluster_to_plants.setdefault(cluster_id, []).append(plant_id)

    reconciled_plants = {k: v.copy() for k, v in plant_forecasts.items()}
    reconciled_clusters = {k: v.copy() for k, v in cluster_forecasts.items()}

    for cluster_id, plant_ids in cluster_to_plants.items():
        if cluster_id not in cluster_forecasts:
            continue

        cluster_df = cluster_forecasts[cluster_id]

        for q in ["p10", "p50", "p90"]:
            # Sum of plant forecasts for this quantile
            plant_sum: pd.Series = pd.concat(
                [plant_forecasts[pid][[q]] for pid in plant_ids], axis=1
            ).sum(axis="columns")
            cluster_target = cluster_df[q]

            # Scale factor: avoid division by zero
            scale = cluster_target / plant_sum.where(plant_sum != 0, other=np.nan)
            scale = scale.fillna(1.0)

            for pid in plant_ids:
                reconciled_plants[pid][q] = (plant_forecasts[pid][q] * scale).clip(lower=0)

        # After reconciliation, cluster totals should equal sum of plant totals
        for q in ["p10", "p50", "p90"]:
            reconciled_clusters[cluster_id][q] = sum(
                reconciled_plants[pid][q] for pid in plant_ids
            )

    return reconciled_plants, reconciled_clusters
