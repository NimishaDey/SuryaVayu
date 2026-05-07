"""
Synthetic data generator for SuryaVayu One.

Generates two years of hourly data for:
- 3 solar plants (Karnataka-like locations)
- 2 wind clusters (Chitradurga / Gadag regions)

Uses pvlib for realistic solar irradiance curves and physics-based wind response.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pvlib

# ---------------------------------------------------------------------------
# Asset registry
# ---------------------------------------------------------------------------

SOLAR_PLANTS = [
    {"plant_id": "SOL_01", "name": "Pavagada Solar", "latitude": 14.10, "longitude": 77.28, "elevation": 650, "capacity_mw": 100.0, "asset_type": "solar", "inverter_class": "string", "commissioning_year": 2020},
    {"plant_id": "SOL_02", "name": "Tumkur Solar", "latitude": 13.34, "longitude": 77.10, "elevation": 820, "capacity_mw": 50.0, "asset_type": "solar", "inverter_class": "central", "commissioning_year": 2018},
    {"plant_id": "SOL_03", "name": "Raichur Solar", "latitude": 16.20, "longitude": 77.36, "elevation": 410, "capacity_mw": 75.0, "asset_type": "solar", "inverter_class": "string", "commissioning_year": 2022},
]

WIND_CLUSTERS = [
    {"plant_id": "WND_01", "name": "Chitradurga Wind", "latitude": 14.23, "longitude": 76.40, "elevation": 780, "capacity_mw": 120.0, "asset_type": "wind", "turbine_class": "IEC_IIA", "commissioning_year": 2017},
    {"plant_id": "WND_02", "name": "Gadag Wind", "latitude": 15.43, "longitude": 75.62, "elevation": 680, "capacity_mw": 90.0, "asset_type": "wind", "turbine_class": "IEC_IA", "commissioning_year": 2019},
]

ALL_ASSETS = SOLAR_PLANTS + WIND_CLUSTERS


# ---------------------------------------------------------------------------
# Time index
# ---------------------------------------------------------------------------

def make_time_index(start: str = "2023-01-01", end: str = "2024-12-31 23:00") -> pd.DatetimeIndex:
    return pd.date_range(start=start, end=end, freq="h", tz="Asia/Kolkata")


# ---------------------------------------------------------------------------
# Weather generation
# ---------------------------------------------------------------------------

def _generate_solar_weather(asset: dict, index: pd.DatetimeIndex, rng: np.random.Generator) -> pd.DataFrame:
    location = pvlib.location.Location(
        latitude=asset["latitude"],
        longitude=asset["longitude"],
        altitude=asset["elevation"],
        tz="Asia/Kolkata",
    )
    cs = location.get_clearsky(index, model="ineichen")  # GHI, DNI, DHI

    # Add realistic cloud-cover noise (seasonal pattern)
    doy = index.day_of_year.values
    monsoon_factor = 0.5 + 0.5 * np.sin((doy - 120) / 365 * 2 * np.pi)  # peak June–Sep
    cloud_noise = rng.beta(2, 2, size=len(index)) * monsoon_factor
    cloud_cover = np.clip(cloud_noise, 0.0, 1.0)

    ghi = np.asarray(cs["ghi"], dtype=float) * (1 - 0.85 * cloud_cover)
    temperature = 25 + 10 * np.sin((doy - 30) / 365 * 2 * np.pi) + rng.normal(0, 2, len(index))

    weather = pd.DataFrame(
        {
            "ghi": np.clip(ghi, 0, None),
            "clearsky_ghi": np.asarray(cs["ghi"], dtype=float),
            "cloud_cover": cloud_cover,
            "temperature_c": temperature,
            "pressure_hpa": 1013.0 - asset["elevation"] * 0.12 + rng.normal(0, 2, len(index)),
        },
        index=index,
    )
    return weather


def _generate_wind_weather(asset: dict, index: pd.DatetimeIndex, rng: np.random.Generator) -> pd.DataFrame:
    doy = index.day_of_year.values
    # Seasonal wind speed: higher in summer (pre-monsoon) and monsoon
    base_wind = 6.0 + 3.0 * np.sin((doy - 60) / 365 * 2 * np.pi)
    wind_speed = np.clip(base_wind + rng.weibull(2, len(index)) * 3, 0, 25)
    wind_dir = (180 + 60 * np.sin(doy / 365 * 2 * np.pi) + rng.normal(0, 30, len(index))) % 360
    temperature = 25 + 8 * np.sin((doy - 30) / 365 * 2 * np.pi) + rng.normal(0, 2, len(index))

    weather = pd.DataFrame(
        {
            "wind_speed_ms": wind_speed,
            "wind_direction_deg": wind_dir,
            "temperature_c": temperature,
            "pressure_hpa": 1013.0 - asset["elevation"] * 0.12 + rng.normal(0, 2, len(index)),
        },
        index=index,
    )
    return weather


# ---------------------------------------------------------------------------
# Generation simulation
# ---------------------------------------------------------------------------

def _simulate_solar_generation(asset: dict, weather: pd.DataFrame, rng: np.random.Generator) -> pd.Series:
    capacity = asset["capacity_mw"]
    age_factor = max(0.85, 1.0 - 0.005 * (2024 - asset["commissioning_year"]))

    # Simple PV model: GHI-based with temperature derating
    irr_ratio = weather["ghi"] / 1000.0
    temp_derate = 1 - 0.004 * np.clip(weather["temperature_c"] - 25, 0, None)
    generation = capacity * age_factor * irr_ratio * temp_derate

    # Add curtailment events (~3% of hours, mostly midday)
    n_curtail = int(0.03 * len(weather))
    curtail_idx = rng.choice(len(weather), n_curtail, replace=False)
    generation.iloc[curtail_idx] *= rng.uniform(0.0, 0.6, n_curtail)

    # Add outage windows (3–5 day outages, 2 per year)
    for _ in range(4):
        start = rng.integers(0, len(weather) - 72)
        duration = rng.integers(24, 72)
        generation.iloc[start : start + duration] = 0.0

    noise = rng.normal(0, 0.01 * capacity, len(weather))
    return np.clip(generation + noise, 0, capacity).rename("generation_mw")


def _simulate_wind_generation(asset: dict, weather: pd.DataFrame, rng: np.random.Generator) -> pd.Series:
    capacity = asset["capacity_mw"]
    age_factor = max(0.88, 1.0 - 0.004 * (2024 - asset["commissioning_year"]))

    ws = np.asarray(weather["wind_speed_ms"], dtype=float)
    # Simplified power curve: cut-in 3 m/s, rated 12 m/s, cut-out 25 m/s
    generation = np.where(
        ws < 3.0, 0.0,
        np.where(ws < 12.0, capacity * age_factor * ((ws - 3) / 9) ** 3,
                 np.where(ws < 25.0, capacity * age_factor, 0.0))
    )

    # Curtailment (grid constraint simulation)
    n_curtail = int(0.04 * len(weather))
    curtail_idx = rng.choice(len(weather), n_curtail, replace=False)
    generation[curtail_idx] *= rng.uniform(0.0, 0.5, n_curtail)

    # Outage windows
    for _ in range(4):
        start = rng.integers(0, len(weather) - 72)
        duration = rng.integers(24, 72)
        generation[start : start + duration] = 0.0

    noise = rng.normal(0, 0.008 * capacity, len(weather))
    return pd.Series(np.clip(generation + noise, 0, capacity), index=weather.index, name="generation_mw")


# ---------------------------------------------------------------------------
# Outage / curtailment flag generation
# ---------------------------------------------------------------------------

def _make_flags(generation: pd.Series, capacity: float) -> pd.DataFrame:
    """Heuristic flags: outage if generation == 0 for 2+ hours; curtailment otherwise."""
    is_zero = generation == 0.0
    # Rolling 2h: mark outage if 2 consecutive zeros
    outage = is_zero.rolling(2, min_periods=2).sum() == 2
    curtailment = is_zero & ~outage
    return pd.DataFrame({"outage_flag": outage.astype(int), "curtailment_flag": curtailment.astype(int)})


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def generate_all(seed: int = 42) -> dict[str, pd.DataFrame]:
    """
    Generate synthetic datasets for all assets.

    Returns a dict mapping plant_id → DataFrame with columns:
        timestamp, plant_id, asset_type, capacity_mw, generation_mw,
        weather features, outage_flag, curtailment_flag
    """
    rng = np.random.default_rng(seed)
    index = make_time_index()
    datasets: dict[str, pd.DataFrame] = {}

    for asset in ALL_ASSETS:
        if asset["asset_type"] == "solar":
            weather = _generate_solar_weather(asset, index, rng)
            gen = _simulate_solar_generation(asset, weather, rng)
        else:
            weather = _generate_wind_weather(asset, index, rng)
            gen = _simulate_wind_generation(asset, weather, rng)

        flags = _make_flags(gen, asset["capacity_mw"])

        df = weather.copy()
        df["generation_mw"] = gen.values
        df["outage_flag"] = flags["outage_flag"].values
        df["curtailment_flag"] = flags["curtailment_flag"].values
        df["plant_id"] = asset["plant_id"]
        df["asset_type"] = asset["asset_type"]
        df["capacity_mw"] = asset["capacity_mw"]
        df["latitude"] = asset["latitude"]
        df["longitude"] = asset["longitude"]
        df["elevation"] = asset["elevation"]
        df["commissioning_year"] = asset["commissioning_year"]

        df.index.name = "timestamp"
        datasets[asset["plant_id"]] = df

    return datasets


def save_all(output_dir: str = "data/synthetic", seed: int = 42) -> None:
    import pathlib
    path = pathlib.Path(output_dir)
    path.mkdir(parents=True, exist_ok=True)
    datasets = generate_all(seed=seed)
    for plant_id, df in datasets.items():
        df.to_csv(path / f"{plant_id}.csv")
    print(f"Saved {len(datasets)} datasets to {output_dir}")

    # Also save asset registry
    import json
    with open(path / "assets.json", "w") as f:
        json.dump(ALL_ASSETS, f, indent=2)
    print("Saved assets.json")


if __name__ == "__main__":
    save_all()
