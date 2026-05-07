"""
Training script — generates synthetic data and trains all forecasters.

Run from the project root:
    poetry run python scripts/train.py
"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "src"))

from suryavayu.ingestion.synthetic import generate_all, save_all, ALL_ASSETS
from suryavayu.models.quantile_lgbm import train_all_assets

if __name__ == "__main__":
    print("=== Step 1: Generating synthetic data ===")
    save_all(output_dir="data/synthetic", seed=42)

    print("\n=== Step 2: Training quantile models ===")
    datasets = generate_all(seed=42)
    forecasters = train_all_assets(datasets, ALL_ASSETS, output_dir="models")

    print(f"\nDone. Trained {len(forecasters)} models.")
    print("Start the API with: poetry run suryavayu-api")
