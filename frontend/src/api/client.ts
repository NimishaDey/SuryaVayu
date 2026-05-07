import axios from "axios";

// API endpoint configuration
const BASE_URL = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

export const api = axios.create({ baseURL: BASE_URL });

export interface Asset {
  plant_id: string;
  name: string;
  asset_type: "solar" | "wind";
  capacity_mw: number;
  latitude: number;
  longitude: number;
  elevation: number;
  commissioning_year: number;
}

export interface HourlyPoint {
  timestamp: string;
  p10: number;
  p50: number;
  p90: number;
}

export interface DriverInfo {
  feature: string;
  importance: number;
}

export interface ForecastResponse {
  plant_id: string;
  asset_type: string;
  capacity_mw: number;
  confidence: "HIGH" | "MEDIUM" | "LOW";
  fallback_used: boolean;
  fallback_strategy: string | null;
  forecast: HourlyPoint[];
  top_drivers: DriverInfo[];
  active_simulations: string[];
  simulation_warnings: string[];
}

export interface ClusterForecastResponse {
  cluster_id: string;
  confidence: "HIGH" | "MEDIUM" | "LOW";
  forecast: HourlyPoint[];
}

export interface HistoryPoint {
  timestamp: string;
  actual_mw: number;
}

export interface HistoryResponse {
  plant_id: string;
  history: HistoryPoint[];
}

export interface MetricsResponse {
  plant_id: string;
  mae_mw: number;
  rmse_mw: number;
  interval_coverage_pct: number;
  n_samples: number;
  simulated: boolean;
  active_simulations: string[];
}

export interface SimulationFlags {
  remove_weather_feed: boolean;
  inject_curtailment: boolean;
  simulate_storm: boolean;
  add_sensor_anomaly: boolean;
}

export async function fetchAssets(): Promise<Asset[]> {
  const { data } = await api.get<{ assets: Asset[] }>("/assets");
  return data.assets;
}

export async function fetchForecast(
  plantId: string,
  horizonHours = 24,
  startIso?: string,
  simulation?: SimulationFlags,
): Promise<ForecastResponse> {
  const anyActive =
    simulation &&
    Object.values(simulation).some(Boolean);

  if (anyActive) {
    // Use POST so we can send simulation flags in the body
    const { data } = await api.post<ForecastResponse>("/forecast", {
      plant_id: plantId,
      horizon_hours: horizonHours,
      ...(startIso ? { start_iso: startIso } : {}),
      simulation,
    });
    return data;
  }

  const { data } = await api.get<ForecastResponse>(`/forecast/${plantId}`, {
    params: {
      horizon_hours: horizonHours,
      ...(startIso ? { start_iso: startIso } : {}),
    },
  });
  return data;
}

export async function fetchClusterForecast(
  clusterId: string,
  horizonHours = 24,
  startIso?: string,
): Promise<ClusterForecastResponse> {
  const { data } = await api.get<ClusterForecastResponse>(
    `/cluster/${clusterId}`,
    {
      params: {
        horizon_hours: horizonHours,
        ...(startIso ? { start_iso: startIso } : {}),
      },
    },
  );
  return data;
}

export async function fetchHistory(
  plantId: string,
  hours = 48,
  beforeIso?: string,
): Promise<HistoryResponse> {
  const { data } = await api.get<HistoryResponse>(`/history/${plantId}`, {
    params: {
      hours,
      ...(beforeIso ? { before_iso: beforeIso } : {}),
    },
  });
  return data;
}

export async function fetchMetrics(
  plantId: string,
  simulation?: SimulationFlags,
): Promise<MetricsResponse> {
  const anyActive = simulation && Object.values(simulation).some(Boolean);
  if (anyActive) {
    const { data } = await api.post<MetricsResponse>(`/metrics/${plantId}`, {
      plant_id: plantId,
      simulation,
    });
    return data;
  }
  const { data } = await api.get<MetricsResponse>(`/metrics/${plantId}`);
  return data;
}

export interface HealthResponse {
  status: string;
  loaded_models: number;
  model_ids: string[];
}

export async function fetchHealth(): Promise<HealthResponse> {
  const { data } = await api.get<HealthResponse>("/health");
  return data;
}
