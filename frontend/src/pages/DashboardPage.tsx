import { useState, useCallback } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  fetchForecast,
  fetchClusterForecast,
  fetchAssets,
  fetchHistory,
  fetchMetrics,
} from "../api/client";
import type { ForecastResponse } from "../api/client";
import { ForecastChart } from "../components/ForecastChart";
import { DriversChart } from "../components/DriversChart";
import { ConfidenceBadge } from "../components/ConfidenceBadge";
import { SummaryCards } from "../components/SummaryCards";
import { PlantMap } from "../components/PlantMap";
import { SimulationPanel, DEFAULT_SIMULATION } from "../components/SimulationPanel";
import type { SimulationFlags } from "../components/SimulationPanel";
import { AccuracyPanel } from "../components/AccuracyPanel";
import { EventPanel } from "../components/EventPanel";
import { OperationalRisk } from "../components/OperationalRisk";
import { SystemStatus } from "../components/SystemStatus";

const CLUSTER_IDS = ["SOLAR_CLUSTER_KA", "WIND_CLUSTER_KA"];
const HORIZON_OPTIONS = [6, 12, 24, 48, 72];

function exportCSV(
  forecast: ForecastResponse,
  history?: { timestamp: string; actual_mw: number }[],
) {
  const histMap = new Map(
    (history ?? []).map((h) => [h.timestamp.slice(0, 16), h.actual_mw]),
  );
  const rows = ["timestamp,p10_mw,p50_mw,p90_mw,actual_mw"];
  for (const pt of forecast.forecast) {
    const actual = histMap.get(pt.timestamp.slice(0, 16)) ?? "";
    rows.push(`${pt.timestamp},${pt.p10},${pt.p50},${pt.p90},${actual}`);
  }
  const blob = new Blob([rows.join("\n")], { type: "text/csv" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `${forecast.plant_id}_${forecast.forecast[0]?.timestamp.slice(0, 10)}_forecast.csv`;
  a.click();
  URL.revokeObjectURL(url);
}

export function DashboardPage() {
  const [selectedPlant, setSelectedPlant] = useState<string | null>(null);
  const [selectedCluster, setSelectedCluster] = useState<string | null>(null);
  const [horizon, setHorizon] = useState(24);
  const [startIso, setStartIso] = useState("");
  const [showHistory, setShowHistory] = useState(false);
  const [showMetrics, setShowMetrics] = useState(true);
  const [showMap, setShowMap] = useState(false);
  const [simulation, setSimulation] = useState<SimulationFlags>(DEFAULT_SIMULATION);

  const { data: assets, isLoading: assetsLoading } = useQuery({
    queryKey: ["assets"],
    queryFn: fetchAssets,
  });

  const { data: forecast, isLoading: forecastLoading } = useQuery({
    queryKey: ["forecast", selectedPlant, horizon, startIso, simulation],
    queryFn: () => fetchForecast(selectedPlant!, horizon, startIso || undefined, simulation),
    enabled: !!selectedPlant,
  });

  const { data: clusterForecast, isLoading: clusterLoading } = useQuery({
    queryKey: ["cluster", selectedCluster, horizon, startIso],
    queryFn: () =>
      fetchClusterForecast(selectedCluster!, horizon, startIso || undefined),
    enabled: !!selectedCluster,
  });

  // Fetch history for overlay — keyed by the first forecast timestamp so it
  // automatically requests the 48 h window immediately before the forecast.
  const firstForecastTs = forecast?.forecast[0]?.timestamp;
  const { data: history } = useQuery({
    queryKey: ["history", selectedPlant, firstForecastTs],
    queryFn: () => fetchHistory(selectedPlant!, 48, firstForecastTs),
    enabled: !!selectedPlant && showHistory && !!firstForecastTs,
  });

  // Prefetch metrics whenever a plant is selected (stale 10 min)
  useQuery({
    queryKey: ["metrics", selectedPlant, simulation],
    queryFn: () => fetchMetrics(selectedPlant!, simulation),
    enabled: !!selectedPlant && showMetrics,
    staleTime: 10 * 60 * 1000,
  });

  const assetMeta = assets?.find((a) => a.plant_id === selectedPlant);

  const handleSelectPlant = useCallback((plantId: string) => {
    setSelectedPlant(plantId);
    setSelectedCluster(null);
  }, []);

  return (
    <div className="dashboard">
      {/* ── Sidebar ── */}
      <aside className="sidebar">
        <div className="logo">
          <span className="logo-sun">☀</span>
          <span className="logo-wind">💨</span>
          <h1>SuryaVayu One</h1>
        </div>

        <div className="section-label">Horizon</div>
        <select
          value={horizon}
          onChange={(e) => setHorizon(Number(e.target.value))}
          className="select"
        >
          {HORIZON_OPTIONS.map((h) => (
            <option key={h} value={h}>
              {h}h
            </option>
          ))}
        </select>

        <div className="section-label">Start Date</div>
        <input
          type="datetime-local"
          className="select"
          value={startIso}
          onChange={(e) => setStartIso(e.target.value)}
          title="Leave empty to forecast from current time"
        />
        {startIso && (
          <button className="clear-btn" onClick={() => setStartIso("")}>
            ✕ Clear
          </button>
        )}

        <div className="section-label">Failure Simulation</div>
        <SimulationPanel flags={simulation} onChange={setSimulation} />

        <div className="section-label">View Options</div>
        <div className="toggle-group">
          <label className="toggle-label">
            <input
              type="checkbox"
              checked={showHistory}
              onChange={(e) => setShowHistory(e.target.checked)}
            />
            Historical overlay
          </label>
          <label className="toggle-label">
            <input
              type="checkbox"
              checked={showMetrics}
              onChange={(e) => setShowMetrics(e.target.checked)}
            />
            Accuracy metrics
          </label>
          <label className="toggle-label">
            <input
              type="checkbox"
              checked={showMap}
              onChange={(e) => setShowMap(e.target.checked)}
            />
            Map view
          </label>
        </div>

        <div className="section-label">Plants</div>
        {assetsLoading && <p className="muted">Loading…</p>}
        {assets?.map((a) => (
          <button
            key={a.plant_id}
            className={`asset-btn ${selectedPlant === a.plant_id ? "active" : ""}`}
            onClick={() => handleSelectPlant(a.plant_id)}
          >
            <span className="asset-icon">
              {a.asset_type === "solar" ? "☀" : "💨"}
            </span>
            <div>
              <div className="asset-name">{a.name}</div>
              <div className="asset-meta">{a.capacity_mw} MW</div>
            </div>
          </button>
        ))}

        <div className="section-label">Clusters</div>
        {CLUSTER_IDS.map((cid) => (
          <button
            key={cid}
            className={`asset-btn ${selectedCluster === cid ? "active" : ""}`}
            onClick={() => {
              setSelectedCluster(cid);
              setSelectedPlant(null);
            }}
          >
            <span className="asset-icon">⚡</span>
            <div>
              <div className="asset-name">{cid.replace(/_/g, " ")}</div>
              <div className="asset-meta">Cluster</div>
            </div>
          </button>
        ))}
      </aside>

      {/* ── Main content ── */}
      <main className="main-content">
        {/* ── Top bar with live system status ── */}
        <div className="topbar">
          <SystemStatus />
        </div>

        {/* Summary cards — always visible once assets load */}
        {assets && assets.length > 0 && (
          <SummaryCards assets={assets} forecast={forecast} />
        )}

        {/* Map view */}
        {showMap && assets && (
          <PlantMap
            assets={assets}
            selectedPlant={selectedPlant}
            onSelectPlant={handleSelectPlant}
            forecast={forecast}
          />
        )}

        {!selectedPlant && !selectedCluster && !showMap && (
          <div className="empty-state">
            <p>Select a plant or cluster from the sidebar to view forecasts.</p>
          </div>
        )}

        {/* ── Plant forecast ── */}
        {selectedPlant && (
          <>
            <div className="page-header">
              <h2>
                {assetMeta?.name ?? selectedPlant}
                <span className="capacity-chip">{assetMeta?.capacity_mw} MW</span>
              </h2>
              <div className="header-actions">
                {forecast && (
                  <ConfidenceBadge
                    confidence={forecast.confidence}
                    fallbackUsed={forecast.fallback_used}
                    fallbackStrategy={forecast.fallback_strategy}
                  />
                )}
                {forecast && (
                  <button
                    className="export-btn"
                    onClick={() => exportCSV(forecast, history?.history)}
                    title="Export forecast to CSV"
                  >
                    ⬇ Export CSV
                  </button>
                )}
              </div>
            </div>

            {forecastLoading && (
              <p className="muted loading">Fetching forecast…</p>
            )}

            {forecast && forecast.simulation_warnings.length > 0 && (
              <div className="sim-warnings">
                {forecast.simulation_warnings.map((w, i) => (
                  <div key={i} className="sim-warning-banner">
                    <span className="sim-warning-icon">⚠</span>
                    <span>{w}</span>
                  </div>
                ))}
              </div>
            )}

            {forecast && (
              <>
                <ForecastChart
                  data={forecast.forecast}
                  capacityMw={forecast.capacity_mw}
                  title={`${horizon}h ahead — P10 / P50 / P90`}
                  history={showHistory ? history?.history : undefined}
                />
                <EventPanel
                  data={forecast.forecast}
                  capacityMw={forecast.capacity_mw}
                  assetType={forecast.asset_type as "solar" | "wind"}
                  fallbackUsed={forecast.fallback_used}
                  fallbackStrategy={forecast.fallback_strategy}
                />
                <OperationalRisk
                  data={forecast.forecast}
                  capacityMw={forecast.capacity_mw}
                />
                {showMetrics && <AccuracyPanel plantId={selectedPlant} simulation={simulation} />}
                <DriversChart drivers={forecast.top_drivers} />
              </>
            )}
          </>
        )}

        {/* ── Cluster forecast ── */}
        {selectedCluster && (
          <>
            <div className="page-header">
              <h2>{selectedCluster.replace(/_/g, " ")}</h2>
              {clusterForecast && (
                <ConfidenceBadge
                  confidence={clusterForecast.confidence}
                  fallbackUsed={false}
                  fallbackStrategy={null}
                />
              )}
            </div>

            {clusterLoading && (
              <p className="muted loading">Aggregating cluster forecast…</p>
            )}

            {clusterForecast && (
              <ForecastChart
                data={clusterForecast.forecast}
                capacityMw={999}
                title={`${horizon}h cluster forecast — P10 / P50 / P90`}
              />
            )}
          </>
        )}
      </main>
    </div>
  );
}
