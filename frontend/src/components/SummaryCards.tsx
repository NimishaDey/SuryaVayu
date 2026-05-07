import type { Asset, ForecastResponse } from "../api/client";

interface Props {
  assets: Asset[];
  forecast?: ForecastResponse;
}

export function SummaryCards({ assets, forecast }: Props) {
  const totalMW = assets.reduce((s, a) => s + a.capacity_mw, 0);
  const solarCount = assets.filter((a) => a.asset_type === "solar").length;
  const windCount = assets.filter((a) => a.asset_type === "wind").length;

  const pts = forecast?.forecast ?? [];
  const avgP50 = pts.length > 0 ? pts.reduce((s, p) => s + p.p50, 0) / pts.length : null;
  const peakP50 = pts.length > 0 ? Math.max(...pts.map((p) => p.p50)) : null;
  const capFactor =
    avgP50 != null && forecast ? (avgP50 / forecast.capacity_mw) * 100 : null;

  return (
    <div className="summary-cards">
      <div className="summary-card">
        <div className="summary-value">
          {totalMW.toFixed(0)} <span className="summary-unit">MW</span>
        </div>
        <div className="summary-label">Fleet Capacity</div>
      </div>

      <div className="summary-card">
        <div className="summary-value">{assets.length}</div>
        <div className="summary-label">
          ☀ {solarCount} Solar · 💨 {windCount} Wind
        </div>
      </div>

      {avgP50 != null && (
        <div className="summary-card">
          <div className="summary-value">
            {avgP50.toFixed(1)} <span className="summary-unit">MW</span>
          </div>
          <div className="summary-label">Avg Forecast Output</div>
        </div>
      )}

      {peakP50 != null && (
        <div className="summary-card">
          <div className="summary-value">
            {peakP50.toFixed(1)} <span className="summary-unit">MW</span>
          </div>
          <div className="summary-label">Peak Forecast</div>
        </div>
      )}

      {capFactor != null && (
        <div className="summary-card">
          <div className="summary-value">
            {capFactor.toFixed(1)} <span className="summary-unit">%</span>
          </div>
          <div className="summary-label">Capacity Factor</div>
        </div>
      )}

      {forecast && (
        <div
          className={`summary-card summary-card-conf summary-card-conf--${forecast.confidence.toLowerCase()}`}
        >
          <div className="summary-value">{forecast.confidence}</div>
          <div className="summary-label">Model Confidence</div>
        </div>
      )}
    </div>
  );
}
