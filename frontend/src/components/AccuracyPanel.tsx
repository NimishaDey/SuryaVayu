import { useQuery } from "@tanstack/react-query";
import { fetchMetrics } from "../api/client";
import type { SimulationFlags } from "./SimulationPanel";

interface Props {
  plantId: string;
  simulation?: SimulationFlags;
}

export function AccuracyPanel({ plantId, simulation }: Props) {
  const { data, isLoading, isError } = useQuery({
    queryKey: ["metrics", plantId, simulation],
    queryFn: () => fetchMetrics(plantId, simulation),
    staleTime: 10 * 60 * 1000,
  });

  if (isLoading) return <p className="muted">Computing accuracy metrics…</p>;
  if (isError || !data) return null;

  const coverageClass =
    data.interval_coverage_pct >= 75
      ? "metric-good"
      : data.interval_coverage_pct >= 55
      ? "metric-warn"
      : "metric-bad";

  return (
    <div className="chart-card">
      <h3>
        Forecast Accuracy{" "}
        <span className="metrics-subtitle">
          — last 7-day backtest · {data.n_samples} samples
        </span>
        {data.simulated && (
          <span className="metrics-sim-badge">⚡ SIMULATED FAILURE</span>
        )}
      </h3>
      {data.simulated && (
        <div className="metrics-sim-warning">
          ⚠ Accuracy degraded by active simulation — numbers reflect model
          performance under injected faults, not real-world baseline.
        </div>
      )}
      <div className="metrics-row">
        <div className="metric-item">
          <div className="metric-value">
            {data.mae_mw.toFixed(1)}
            <span className="metric-unit"> MW</span>
          </div>
          <div className="metric-label">MAE (P50)</div>
        </div>
        <div className="metric-item">
          <div className="metric-value">
            {data.rmse_mw.toFixed(1)}
            <span className="metric-unit"> MW</span>
          </div>
          <div className="metric-label">RMSE (P50)</div>
        </div>
        <div className="metric-item">
          <div className={`metric-value ${coverageClass}`}>
            {data.interval_coverage_pct.toFixed(1)}
            <span className="metric-unit">%</span>
          </div>
          <div className="metric-label">P10–P90 Coverage</div>
          <div className="metric-hint">target ≥ 80%</div>
        </div>
      </div>
    </div>
  );
}
