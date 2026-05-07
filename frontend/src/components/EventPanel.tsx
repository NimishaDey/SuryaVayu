import type { HourlyPoint } from "../api/client";

type EventSeverity = "critical" | "warning" | "info";

interface ChangeEvent {
  id: string;
  severity: EventSeverity;
  icon: string;
  message: string;
  detail: string;
}

interface Props {
  data: HourlyPoint[];
  capacityMw: number;
  assetType: "solar" | "wind";
  fallbackUsed: boolean;
  fallbackStrategy: string | null;
}

function fmt(iso: string): string {
  return iso.slice(11, 16); // "HH:MM"
}

function detectEvents(
  data: HourlyPoint[],
  capacityMw: number,
  assetType: "solar" | "wind",
  fallbackUsed: boolean,
  fallbackStrategy: string | null,
): ChangeEvent[] {
  const events: ChangeEvent[] = [];

  if (!data || data.length === 0) return events;

  // ── 1. Fallback activated ──────────────────────────────────────────────
  if (fallbackUsed) {
    events.push({
      id: "fallback",
      severity: "critical",
      icon: "⛔",
      message: "Missing weather feed → fallback model activated",
      detail: fallbackStrategy
        ? `Strategy: ${fallbackStrategy.replace(/_/g, " ")}`
        : "Persistence baseline in use — accuracy may be reduced",
    });
  }

  // Per-hour band widths relative to capacity
  const bands = data.map((pt) => (pt.p90 - pt.p10) / capacityMw);

  // Only consider day-time hours (p90 ≥ 1% of capacity)
  const dayIndices = data.reduce<number[]>((acc, pt, i) => {
    if (pt.p90 >= capacityMw * 0.01) acc.push(i);
    return acc;
  }, []);

  const avgBand =
    dayIndices.length > 0
      ? dayIndices.reduce((s, i) => s + bands[i], 0) / dayIndices.length
      : 0;

  // ── 2. Peak uncertainty spike ──────────────────────────────────────────
  let maxBandIdx = -1;
  let maxBand = 0;
  for (const i of dayIndices) {
    if (bands[i] > maxBand) {
      maxBand = bands[i];
      maxBandIdx = i;
    }
  }
  if (maxBandIdx >= 0 && avgBand > 0) {
    const delta = maxBand - avgBand;
    if (delta > 0.12) {
      const pct = Math.round(delta * 100);
      const t = fmt(data[maxBandIdx].timestamp);
      const cause =
        assetType === "solar"
          ? "Cloud front likely detected"
          : "Turbulent wind pattern detected";
      events.push({
        id: "uncertainty_spike",
        severity: "warning",
        icon: "⚠",
        message: `${cause} → uncertainty widened +${pct}% at ${t}`,
        detail: `Band at peak: ${Math.round(maxBand * 100)}% of capacity vs ${Math.round(avgBand * 100)}% average`,
      });
    }
  }

  // ── 3. Sudden generation ramp ──────────────────────────────────────────
  let maxRampIdx = -1;
  let maxRampVal = 0;
  for (let i = 1; i < data.length; i++) {
    const ramp = Math.abs(data[i].p50 - data[i - 1].p50) / capacityMw;
    if (ramp > maxRampVal) {
      maxRampVal = ramp;
      maxRampIdx = i;
    }
  }
  if (maxRampIdx >= 0 && maxRampVal > 0.15) {
    const pt = data[maxRampIdx];
    const prev = data[maxRampIdx - 1];
    const t = fmt(pt.timestamp);
    const rampMw = Math.round(Math.abs(pt.p50 - prev.p50));
    const isUp = pt.p50 > prev.p50;
    const label =
      assetType === "wind"
        ? `Sudden wind ${isUp ? "ramp-up" : "ramp-down"} expected at ${t}`
        : `Sharp generation ${isUp ? "surge" : "drop"} expected at ${t}`;
    events.push({
      id: "ramp",
      severity: "warning",
      icon: "⚠",
      message: label,
      detail: `~${rampMw} MW change in one hour (${Math.round(maxRampVal * 100)}% of capacity)`,
    });
  }

  // ── 4. Prolonged low-confidence window (3+ consecutive hours > 30%) ──
  let runStart = -1;
  let runLen = 0;
  let best = { start: -1, len: 0 };
  for (let i = 0; i < data.length; i++) {
    if (data[i].p90 >= capacityMw * 0.01 && bands[i] > 0.3) {
      if (runLen === 0) runStart = i;
      runLen++;
      if (runLen > best.len) best = { start: runStart, len: runLen };
    } else {
      runLen = 0;
    }
  }
  if (best.len >= 3) {
    const from = fmt(data[best.start].timestamp);
    const to = fmt(data[best.start + best.len - 1].timestamp);
    events.push({
      id: "low_conf_window",
      severity: "warning",
      icon: "⚠",
      message: `Sustained uncertainty window ${from}–${to} (${best.len}h)`,
      detail:
        "Model confidence LOW for extended period — dispatch planning advised",
    });
  }

  // ── 5. Peak generation (info) ─────────────────────────────────────────
  let peakIdx = 0;
  for (let i = 1; i < data.length; i++) {
    if (data[i].p50 > data[peakIdx].p50) peakIdx = i;
  }
  if (data[peakIdx].p50 > 0) {
    events.push({
      id: "peak",
      severity: "info",
      icon: "ℹ",
      message: `Peak generation ${Math.round(data[peakIdx].p50)} MW forecast at ${fmt(data[peakIdx].timestamp)}`,
      detail: `Range: P10 ${Math.round(data[peakIdx].p10)} MW → P90 ${Math.round(data[peakIdx].p90)} MW`,
    });
  }

  return events;
}

const SEVERITY_COLOR: Record<EventSeverity, string> = {
  critical: "#ef4444",
  warning: "#f59e0b",
  info: "#22d3ee",
};

export function EventPanel({
  data,
  capacityMw,
  assetType,
  fallbackUsed,
  fallbackStrategy,
}: Props) {
  const events = detectEvents(
    data,
    capacityMw,
    assetType,
    fallbackUsed,
    fallbackStrategy,
  );

  return (
    <div className="chart-card event-panel">
      <div className="chart-title">Forecast Change Events</div>
      {events.length === 0 ? (
        <div className="event-nominal">
          <span className="event-nominal-check">✔</span>
          All systems nominal — no anomalies detected
        </div>
      ) : (
        <ul className="event-list">
          {events.map((ev) => (
            <li
              key={ev.id}
              className={`event-item event-item--${ev.severity}`}
              style={{ borderLeftColor: SEVERITY_COLOR[ev.severity] }}
            >
              <span
                className="event-icon"
                style={{ color: SEVERITY_COLOR[ev.severity] }}
              >
                {ev.icon}
              </span>
              <div className="event-body">
                <div className="event-message">{ev.message}</div>
                <div className="event-detail">{ev.detail}</div>
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
