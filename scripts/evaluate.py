"""
Evaluation script — measures model accuracy vs persistence baseline.

Run from project root:
    poetry run python scripts/evaluate.py
"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "src"))

import numpy as np
from suryavayu.ingestion.synthetic import generate_all, ALL_ASSETS
from suryavayu.models.quantile_lgbm import QuantileForecaster
from suryavayu.features.pipeline import build_feature_matrix, get_feature_cols


def evaluate_all():
    datasets = generate_all(seed=42)
    
    print("=" * 75)
    print(f"{'Asset':8} | {'MAE(MW)':>8} | {'Base':>8} | {'Skill%':>7} | {'nMAE%':>6} | {'Cov%':>5} | {'Scale':>5}")
    print("-" * 75)
    
    total_skill = []
    
    for asset in ALL_ASSETS:
        pid = asset["plant_id"]
        df = datasets[pid]
        cap = asset["capacity_mw"]
        
        # Load trained model
        forecaster = QuantileForecaster.load(f"models/{pid}")
        scale = getattr(forecaster, "coverage_scale", 1.0)
        
        # Build feature matrix to determine clean rows
        feat_df = build_feature_matrix(
            df,
            asset["asset_type"],
            cap,
            asset["latitude"],
            asset["longitude"],
            asset["elevation"],
            asset["commissioning_year"],
        )
        cols = get_feature_cols(asset["asset_type"])
        mask = feat_df[cols + ["generation_mw"]].notna().all(axis=1)
        clean_idx = feat_df[mask].index
        n = len(clean_idx)
        
        # Test on last 15% (held out from training)
        n_test = int(0.15 * n)
        test_idx = clean_idx[-n_test:]
        
        # Get predictions on test period
        test_df = df.loc[:test_idx[-1]]
        pred_df = forecaster.predict(test_df)
        pred_df = pred_df.loc[test_idx]
        actuals = np.asarray(df.loc[test_idx, "generation_mw"], dtype=float)
        
        p10 = np.asarray(pred_df["p10"], dtype=float)
        p50 = np.asarray(pred_df["p50"], dtype=float)
        p90 = np.asarray(pred_df["p90"], dtype=float)
        
        # Metrics
        mae = np.mean(np.abs(p50 - actuals))
        
        # Baseline: 24h persistence
        persistence = np.asarray(df["generation_mw"].shift(24).loc[test_idx], dtype=float)
        mae_baseline = np.mean(np.abs(persistence - actuals))
        
        skill = (1 - mae / mae_baseline) * 100
        total_skill.append(skill)
        
        nmae = mae / cap * 100
        coverage = np.mean((actuals >= p10) & (actuals <= p90)) * 100
        
        print(f"{pid:8} | {mae:8.2f} | {mae_baseline:8.2f} | {skill:7.1f} | {nmae:6.1f} | {coverage:5.0f} | {scale:.1f}")
    
    print("-" * 75)
    print(f"{'Average':8} | {'':>8} | {'':>8} | {np.mean(total_skill):7.1f} | {'':>6} | {'':>5} |")
    print("=" * 75)
    print("\nSkill% > 0 means the model outperforms 24h persistence baseline.")
    print("Coverage% should ideally be ~80% for well-calibrated P10-P90 bands.")


if __name__ == "__main__":
    evaluate_all()
