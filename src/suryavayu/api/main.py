"""
FastAPI application for SuryaVayu One.

Endpoints:
  GET  /health                            — liveness + loaded models
  GET  /assets                            — list all known assets
  POST /forecast                          — plant-level P10/P50/P90 forecast
  GET  /forecast/{plant_id}               — convenience GET with query params
  GET  /cluster/{cluster_id}              — cluster-level aggregated forecast
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Optional

import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from suryavayu.api.registry import registry
from suryavayu.api.schemas import (
    AssetsResponse,
    ClusterForecastResponse,
    DriverInfo,
    ForecastRequest,
    ForecastResponse,
    HealthResponse,
    HistoryPoint,
    HistoryResponse,
    HourlyForecastPoint,
    MetricsResponse,
)
from suryavayu.ingestion.synthetic import generate_all, ALL_ASSETS
from suryavayu.reconciliation.hierarchy import aggregate_to_cluster, DEFAULT_CLUSTER_MAP
from suryavayu.reliability.fallback import (
    ConfidenceLevel,
    check_data_quality,
    get_fallback_forecast,
    score_confidence,
)
from suryavayu.reliability.simulation import apply_curtailment, apply_simulation


# ---------------------------------------------------------------------------
# Startup / shutdown
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    models_dir = os.getenv("MODELS_DIR", "models")
    data_dir = os.getenv("DATA_DIR", "data/synthetic")
    registry.load_all(models_dir=models_dir, data_dir=data_dir)
    print(f"Loaded models: {registry.list_ids()}")
    yield


app = FastAPI(
    title="SuryaVayu One",
    description="AI forecasting layer for solar and wind generation",
    version="0.1.0",
    lifespan=lifespan,
)

# CORS — restrict to explicit origins in production via env var
_allowed_origins = os.getenv("CORS_ORIGINS", "http://localhost:5173,http://localhost:5174,http://localhost:8080").split(",")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in _allowed_origins],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_horizon_index(start_iso: Optional[str], horizon_hours: int) -> pd.DatetimeIndex:
    if start_iso:
        start = pd.Timestamp(start_iso)
        if start.tzinfo is None:
            start = start.tz_localize("Asia/Kolkata")
    else:
        now = datetime.now(tz=timezone.utc).astimezone()
        start = pd.Timestamp(now).ceil("h").tz_convert("Asia/Kolkata")
    return pd.date_range(start=start, periods=horizon_hours, freq="h", tz="Asia/Kolkata")


def _get_recent_history(plant_id: str, lookback_hours: int = 240) -> pd.DataFrame:
    """
    Return the most recent `lookback_hours` of synthetic data for a plant.
    Used to build lag features and provide history for persistence fallback.
    """
    datasets = generate_all(seed=42)
    df = datasets.get(plant_id)
    if df is None:
        raise HTTPException(status_code=404, detail=f"Plant {plant_id} not found")
    return df.tail(lookback_hours)


def _df_for_inference(plant_id: str, horizon_index: pd.DatetimeIndex) -> pd.DataFrame:
    """
    Construct an inference DataFrame for the given horizon by combining
    recent history (for lag features) with a same-time weather analog.

    For each forecast hour we look up the closest matching hour from the last
    10 days (24 h back first, then 48 h, …, 168 h) so that weather inputs
    reflect the realistic diurnal pattern instead of a constant forward-fill.
    Generation values from the analog row are kept so that lag features
    (gen_lag_24h, gen_lag_168h, …) receive plausible values at inference time.
    """
    history = _get_recent_history(plant_id, lookback_hours=240)  # 10 days

    future_rows_list: list[pd.DataFrame] = []
    for ts in horizon_index:
        analog_row: pd.DataFrame | None = None
        for lag_h in [24, 48, 72, 96, 120, 144, 168]:
            lag_ts = ts - pd.Timedelta(hours=lag_h)
            if lag_ts in history.index:
                row = history.loc[[lag_ts]].copy()
                row.index = pd.DatetimeIndex([ts])
                analog_row = row
                break
        if analog_row is None:
            row = history.iloc[[-1]].copy()
            row.index = pd.DatetimeIndex([ts])
            analog_row = row
        future_rows_list.append(analog_row)

    future_rows = pd.concat(future_rows_list)
    combined = pd.concat([history, future_rows])
    combined = combined[~combined.index.duplicated(keep="last")]
    return combined


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok", models_loaded=registry.list_ids())


@app.get("/assets", response_model=AssetsResponse)
def list_assets() -> AssetsResponse:
    return AssetsResponse(assets=ALL_ASSETS)


def _get_asset_meta(plant_id: str) -> Optional[dict]:
    """Get asset metadata from registry or ALL_ASSETS fallback."""
    meta = registry.get_asset_meta(plant_id)
    if meta is not None:
        return meta
    # Fallback to ALL_ASSETS
    for asset in ALL_ASSETS:
        if asset["plant_id"] == plant_id:
            return asset
    return None


@app.post("/forecast", response_model=ForecastResponse)
def forecast(req: ForecastRequest) -> ForecastResponse:
    plant_id = req.plant_id
    asset_meta = _get_asset_meta(plant_id)
    if asset_meta is None:
        raise HTTPException(status_code=404, detail=f"Plant {plant_id} not found in registry")

    forecaster = registry.get(plant_id)
    horizon_index = _make_horizon_index(req.start_iso, req.horizon_hours)
    inference_df = _df_for_inference(plant_id, horizon_index)

    # ── Failure simulation (applied BEFORE QC so the pipeline reacts) ──
    active_simulations: list[str] = []
    simulation_warnings: list[str] = []
    if req.simulation is not None:
        inference_df, active_simulations, simulation_warnings = apply_simulation(
            inference_df, asset_meta["asset_type"], req.simulation
        )

    # Data quality + confidence
    dq = check_data_quality(inference_df, asset_meta["asset_type"])
    confidence = score_confidence(inference_df, asset_meta["asset_type"], dq)

    fallback_used = False
    fallback_strategy: Optional[str] = None
    forecast_df: pd.DataFrame

    if confidence == ConfidenceLevel.LOW or forecaster is None:
        history_series = inference_df["generation_mw"] if "generation_mw" in inference_df.columns else None
        wind_speed = inference_df.get("wind_speed_ms")
        forecast_df, fallback_strategy = get_fallback_forecast(
            asset_type=asset_meta["asset_type"],
            horizon_index=horizon_index,
            capacity_mw=asset_meta["capacity_mw"],
            latitude=asset_meta["latitude"],
            longitude=asset_meta["longitude"],
            elevation=asset_meta["elevation"],
            history=history_series,
            wind_speed_forecast=wind_speed.reindex(horizon_index) if wind_speed is not None else None,
        )
        fallback_used = True
        top_drivers: list[DriverInfo] = []
    else:
        forecast_df = forecaster.predict(inference_df.loc[inference_df.index <= horizon_index[-1]])
        forecast_df = forecast_df.reindex(horizon_index).ffill().fillna(0.0)

        # SHAP drivers
        try:
            shap_df = forecaster.explain(inference_df, n_hours=min(24, len(inference_df)))
            top5 = shap_df.head(5)
            top_drivers = [
                DriverInfo(feature=str(feat), importance=float(imp))
                for feat, imp in zip(top5.index, top5["mean_abs_shap"])
            ]
        except Exception:
            top_drivers = []

    # Widen uncertainty bands automatically for MEDIUM confidence
    if confidence == ConfidenceLevel.MEDIUM:
        spread = (forecast_df["p90"] - forecast_df["p10"]) * 0.20
        forecast_df["p10"] = np.clip(forecast_df["p10"] - spread, 0, None)
        forecast_df["p90"] = forecast_df["p90"] + spread

    # ── Curtailment simulation (applied AFTER model / fallback) ──────────
    if req.simulation is not None and req.simulation.inject_curtailment:
        forecast_df, curtailment_warning = apply_curtailment(
            forecast_df, asset_meta["capacity_mw"]
        )
        active_simulations.append("inject_curtailment")
        simulation_warnings.append(curtailment_warning)

    _idx = forecast_df.index
    _p10: np.ndarray = forecast_df["p10"].to_numpy(dtype=float)
    _p50: np.ndarray = forecast_df["p50"].to_numpy(dtype=float)
    _p90: np.ndarray = forecast_df["p90"].to_numpy(dtype=float)
    points = [
        HourlyForecastPoint(
            timestamp=_idx[i].isoformat(),
            p10=round(float(_p10[i]), 3),
            p50=round(float(_p50[i]), 3),
            p90=round(float(_p90[i]), 3),
        )
        for i in range(len(forecast_df))
    ]

    return ForecastResponse(
        plant_id=plant_id,
        asset_type=asset_meta["asset_type"],
        capacity_mw=asset_meta["capacity_mw"],
        confidence=confidence.value,
        fallback_used=fallback_used,
        fallback_strategy=fallback_strategy,
        forecast=points,
        top_drivers=top_drivers,
        active_simulations=active_simulations,
        simulation_warnings=simulation_warnings,
    )


@app.get("/forecast/{plant_id}", response_model=ForecastResponse)
def forecast_get(
    plant_id: str,
    horizon_hours: int = Query(24, ge=1, le=168),
    start_iso: Optional[str] = Query(None),
) -> ForecastResponse:
    return forecast(ForecastRequest(plant_id=plant_id, horizon_hours=horizon_hours, start_iso=start_iso))


@app.get("/cluster/{cluster_id}", response_model=ClusterForecastResponse)
def cluster_forecast(
    cluster_id: str,
    horizon_hours: int = Query(24, ge=1, le=168),
    start_iso: Optional[str] = Query(None),
) -> ClusterForecastResponse:
    # Find plants belonging to this cluster
    plant_ids = [pid for pid, cid in DEFAULT_CLUSTER_MAP.items() if cid == cluster_id]
    if not plant_ids:
        raise HTTPException(status_code=404, detail=f"Cluster {cluster_id} not found")

    plant_forecasts: dict[str, pd.DataFrame] = {}
    confidence_votes: list[str] = []

    for pid in plant_ids:
        req = ForecastRequest(plant_id=pid, horizon_hours=horizon_hours, start_iso=start_iso)
        resp = forecast(req)
        df = pd.DataFrame(
            [{"p10": p.p10, "p50": p.p50, "p90": p.p90} for p in resp.forecast],
            index=pd.DatetimeIndex([p.timestamp for p in resp.forecast]),
        )
        plant_forecasts[pid] = df
        confidence_votes.append(resp.confidence)

    cluster_df = aggregate_to_cluster(plant_forecasts, cluster_map={p: cluster_id for p in plant_ids})
    result_df = cluster_df[cluster_id]

    # Cluster confidence = worst of plant confidences
    order = [ConfidenceLevel.HIGH, ConfidenceLevel.MEDIUM, ConfidenceLevel.LOW]
    worst = max(confidence_votes, key=lambda c: order.index(ConfidenceLevel(c)))

    _cidx = result_df.index
    _cp10: np.ndarray = result_df["p10"].to_numpy(dtype=float)
    _cp50: np.ndarray = result_df["p50"].to_numpy(dtype=float)
    _cp90: np.ndarray = result_df["p90"].to_numpy(dtype=float)
    points = [
        HourlyForecastPoint(
            timestamp=pd.Timestamp(_cidx[i]).isoformat(),
            p10=round(float(_cp10[i]), 3),
            p50=round(float(_cp50[i]), 3),
            p90=round(float(_cp90[i]), 3),
        )
        for i in range(len(result_df))
    ]

    return ClusterForecastResponse(cluster_id=cluster_id, confidence=worst, forecast=points)


@app.get("/history/{plant_id}", response_model=HistoryResponse)
def get_history(
    plant_id: str,
    hours: int = Query(48, ge=1, le=720),
    before_iso: Optional[str] = Query(None),
) -> HistoryResponse:
    datasets = generate_all(seed=42)
    df = datasets.get(plant_id)
    if df is None:
        raise HTTPException(status_code=404, detail=f"Plant {plant_id} not found")
    if "generation_mw" not in df.columns:
        raise HTTPException(status_code=422, detail="No generation data available")

    if before_iso:
        before_ts = pd.Timestamp(before_iso)
        if before_ts.tzinfo is None:
            before_ts = before_ts.tz_localize("Asia/Kolkata")
        else:
            before_ts = before_ts.tz_convert("Asia/Kolkata")
        subset = df.loc[df.index < before_ts].tail(hours)
    else:
        subset = df.tail(hours)

    points = [
        HistoryPoint(
            timestamp=subset.index[i].isoformat(),
            actual_mw=round(float(subset["generation_mw"].iloc[i]), 3),
        )
        for i in range(len(subset))
    ]
    return HistoryResponse(plant_id=plant_id, history=points)


@app.post("/metrics/{plant_id}", response_model=MetricsResponse)
@app.get("/metrics/{plant_id}", response_model=MetricsResponse)
def get_metrics(
    plant_id: str,
    req: Optional[ForecastRequest] = None,
) -> MetricsResponse:
    datasets = generate_all(seed=42)
    df = datasets.get(plant_id)
    if df is None:
        raise HTTPException(status_code=404, detail=f"Plant {plant_id} not found")

    asset_meta_dict = _get_asset_meta(plant_id)
    if asset_meta_dict is None:
        raise HTTPException(status_code=404, detail=f"Plant {plant_id} metadata not found")

    n_test = 7 * 24  # last 7 days
    test_df = df.tail(n_test).copy()
    actuals: np.ndarray = np.asarray(test_df["generation_mw"].to_numpy(), dtype=float)

    # ── Apply simulation faults to the test window ────────────────────────
    active_simulations: list[str] = []
    sim_flags = req.simulation if req is not None and req.simulation is not None else None
    if sim_flags is not None:
        test_df, active_simulations, _ = apply_simulation(
            test_df, asset_meta_dict["asset_type"], sim_flags
        )

    forecaster = registry.get(plant_id)
    p10_arr: np.ndarray = np.zeros(n_test)
    p50_arr: np.ndarray = np.zeros(n_test)
    p90_arr: np.ndarray = np.zeros(n_test)

    model_used = False
    if forecaster is not None:
        try:
            lookback_df = df.tail(n_test + 72).copy()
            # Apply same simulation to the lookback context too
            if sim_flags is not None:
                lookback_df, _, _ = apply_simulation(
                    lookback_df, asset_meta_dict["asset_type"], sim_flags
                )
            pred_df = forecaster.predict(lookback_df)
            pred_df = pred_df.reindex(test_df.index).ffill().fillna(0.0)
            p10_arr = np.clip(np.asarray(pred_df["p10"].to_numpy(), dtype=float), 0.0, None)
            p50_arr = np.asarray(pred_df["p50"].to_numpy(), dtype=float)
            p90_arr = np.asarray(pred_df["p90"].to_numpy(), dtype=float)
            model_used = True
        except Exception:
            pass

    if not model_used:
        # 24h-persistence fallback
        all_gen = np.asarray(df["generation_mw"].to_numpy(), dtype=float)
        start_idx = len(df) - n_test
        lag_start = max(0, start_idx - 24)
        raw = all_gen[lag_start: lag_start + n_test]
        if len(raw) < n_test:
            raw = np.pad(raw, (n_test - len(raw), 0), "edge")
        p50_arr = raw[:n_test]
        spread = float(actuals.std()) * 0.3
        p10_arr = np.clip(p50_arr - spread, 0.0, None)
        p90_arr = p50_arr + spread

    # ── Curtailment also degrades coverage ───────────────────────────────
    if sim_flags is not None and sim_flags.inject_curtailment:
        hard_cap = asset_meta_dict["capacity_mw"] * 0.65
        p50_arr = np.clip(p50_arr, 0.0, hard_cap)
        p10_arr = np.clip(p10_arr, 0.0, hard_cap)
        p90_arr = np.clip(p90_arr, 0.0, hard_cap * 1.05)
        if "inject_curtailment" not in active_simulations:
            active_simulations.append("inject_curtailment")

    mae = float(np.mean(np.abs(p50_arr - actuals)))
    rmse = float(np.sqrt(np.mean((p50_arr - actuals) ** 2)))
    coverage = float(np.mean((actuals >= p10_arr) & (actuals <= p90_arr))) * 100.0

    return MetricsResponse(
        plant_id=plant_id,
        mae_mw=round(mae, 2),
        rmse_mw=round(rmse, 2),
        interval_coverage_pct=round(coverage, 1),
        n_samples=int(len(actuals)),
        simulated=len(active_simulations) > 0,
        active_simulations=active_simulations,
    )


def start() -> None:
    import uvicorn
    uvicorn.run("suryavayu.api.main:app", host="0.0.0.0", port=8000, reload=True)
