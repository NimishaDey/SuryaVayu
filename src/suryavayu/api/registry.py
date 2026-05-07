"""
Model registry — loads and caches trained forecasters.
Call `registry.load_all()` at application startup.
"""

from __future__ import annotations

import json
import pathlib
import pickle
from typing import Optional

from suryavayu.models.quantile_lgbm import QuantileForecaster


class ModelRegistry:
    def __init__(self) -> None:
        self._forecasters: dict[str, QuantileForecaster] = {}
        self._asset_registry: list[dict] = []

    def load_all(self, models_dir: str = "models", data_dir: str = "data/synthetic") -> None:
        """Load all persisted forecasters and asset metadata."""
        models_path = pathlib.Path(models_dir)
        data_path = pathlib.Path(data_dir)

        # Load asset registry
        registry_file = data_path / "assets.json"
        if registry_file.exists():
            with open(registry_file) as f:
                self._asset_registry = json.load(f)

        # Load each model directory
        if models_path.exists():
            for plant_dir in models_path.iterdir():
                pkl_file = plant_dir / "forecaster.pkl"
                if pkl_file.exists():
                    with open(pkl_file, "rb") as f:
                        forecaster: QuantileForecaster = pickle.load(f)
                    self._forecasters[plant_dir.name] = forecaster

    def get(self, plant_id: str) -> Optional[QuantileForecaster]:
        return self._forecasters.get(plant_id)

    def list_ids(self) -> list[str]:
        return list(self._forecasters.keys())

    @property
    def asset_registry(self) -> list[dict]:
        return self._asset_registry

    def get_asset_meta(self, plant_id: str) -> Optional[dict]:
        for asset in self._asset_registry:
            if asset["plant_id"] == plant_id:
                return asset
        return None


# Singleton instance
registry = ModelRegistry()
