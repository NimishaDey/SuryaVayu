import {
  ComposedChart,
  Area,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  ResponsiveContainer,
} from "recharts";
import type { HourlyPoint, HistoryPoint } from "../api/client";

interface Props {
  data: HourlyPoint[];
  capacityMw: number;
  title: string;
  history?: HistoryPoint[];
}

type SlotConfidence = "HIGH" | "MEDIUM" | "LOW" | "NIGHT";

function getSlotConfidence(pt: HourlyPoint, capacityMw: number): SlotConfidence {
  // Nighttime — both P50 and P90 are near zero (solar only)
  if (pt.p90 < capacityMw * 0.01) return "NIGHT";
  const bandWidth = pt.p90 - pt.p10;
  const relativeBand = bandWidth / capacityMw;
  if (relativeBand <= 0.15) return "HIGH";
  if (relativeBand <= 0.30) return "MEDIUM";
  return "LOW";
}

const CONF_COLOR: Record<SlotConfidence, string> = {
  HIGH:   "#22c55e",
  MEDIUM: "#f59e0b",
  LOW:    "#ef4444",
  NIGHT:  "repeating-linear-gradient(45deg, #334155 0px, #334155 4px, #1e293b 4px, #1e293b 8px)",
};

const CONF_LABEL: Record<SlotConfidence, string> = {
  HIGH:   "High confidence",
  MEDIUM: "Medium confidence",
  LOW:    "Low confidence",
  NIGHT:  "Night (zero generation)",
};

function formatTs(iso: string): string {
  const d = new Date(iso);
  return `${d.getMonth() + 1}/${d.getDate()} ${String(d.getHours()).padStart(2, "0")}:00`;
}

// ─── Reliability Timeline ────────────────────────────────────────────────────
interface TimelineProps {
  data: HourlyPoint[];
  capacityMw: number;
}

function ReliabilityTimeline({ data, capacityMw }: TimelineProps) {
  if (data.length === 0) return null;

  // Merge consecutive slots of the same confidence into segments
  type Segment = { conf: SlotConfidence; start: number; end: number; label: string };
  const segments: Segment[] = [];
  data.forEach((pt, i) => {
    const conf = getSlotConfidence(pt, capacityMw);
    if (segments.length === 0 || segments[segments.length - 1].conf !== conf) {
      segments.push({ conf, start: i, end: i, label: formatTs(pt.timestamp) });
    } else {
      segments[segments.length - 1].end = i;
    }
  });

  const total = data.length;

  return (
    <div style={{ marginTop: 8 }}>
      <div style={{ fontSize: 10, color: "#94a3b8", marginBottom: 4, letterSpacing: "0.05em", textTransform: "uppercase" }}>
        Forecast Reliability Timeline
      </div>
      <div style={{ display: "flex", height: 14, borderRadius: 6, overflow: "hidden", gap: 1 }}>
        {segments.map((seg, idx) => {
          const widthPct = ((seg.end - seg.start + 1) / total) * 100;
          const isNight = seg.conf === "NIGHT";
          return (
            <div
              key={idx}
              title={`${seg.label}: ${CONF_LABEL[seg.conf]}`}
              style={{
                width: `${widthPct}%`,
                ...(isNight
                  ? { backgroundImage: CONF_COLOR["NIGHT"] }
                  : { background: CONF_COLOR[seg.conf] }),
                opacity: isNight ? 0.7 : 0.85,
                transition: "opacity 0.15s",
                cursor: "default",
              }}
              onMouseEnter={(e) => { (e.currentTarget as HTMLDivElement).style.opacity = "1"; }}
              onMouseLeave={(e) => { (e.currentTarget as HTMLDivElement).style.opacity = isNight ? "0.7" : "0.85"; }}
            />
          );
        })}
      </div>
      {/* Legend */}
      <div style={{ display: "flex", gap: 16, marginTop: 6 }}>
        {(["HIGH", "MEDIUM", "LOW"] as SlotConfidence[]).map((c) => (
          <div key={c} style={{ display: "flex", alignItems: "center", gap: 5, fontSize: 10, color: "#94a3b8" }}>
            <div style={{ width: 10, height: 10, borderRadius: 2, background: CONF_COLOR[c], opacity: 0.85 }} />
            {c === "HIGH" ? "High" : c === "MEDIUM" ? "Medium" : "Low"}
          </div>
        ))}
        <div style={{ display: "flex", alignItems: "center", gap: 5, fontSize: 10, color: "#94a3b8" }}>
          <div style={{ width: 10, height: 10, borderRadius: 2, backgroundImage: CONF_COLOR["NIGHT"], opacity: 0.7 }} />
          Night
        </div>
      </div>
    </div>
  );
}

export function ForecastChart({ data, capacityMw, title, history }: Props) {
  // Build a lookup: hour-key → actual_mw for any overlapping history
  const histMap = new Map(
    (history ?? []).map((h) => [h.timestamp.slice(0, 13), h.actual_mw]),
  );

  // Historical-only rows (before forecast window)
  const forecastKeys = new Set(data.map((p) => p.timestamp.slice(0, 13)));
  const historyOnly = (history ?? []).filter(
    (h) => !forecastKeys.has(h.timestamp.slice(0, 13)),
  );

  type Row = {
    ts: string;
    p50?: number;
    band_low?: number;
    band_high?: number;
    actual?: number;
  };

  const histRows: Row[] = historyOnly.map((h) => ({
    ts: formatTs(h.timestamp),
    actual: +h.actual_mw.toFixed(2),
  }));

  const forecastRows: Row[] = data.map((pt) => ({
    ts: formatTs(pt.timestamp),
    p50: +pt.p50.toFixed(2),
    band_low: +pt.p10.toFixed(2),
    band_high: +pt.p90.toFixed(2),
    actual: histMap.has(pt.timestamp.slice(0, 13))
      ? +(histMap.get(pt.timestamp.slice(0, 13))!.toFixed(2))
      : undefined,
  }));

  const chartData: Row[] = [...histRows, ...forecastRows];

  return (
    <div className="chart-card">
      <h3>{title}</h3>
      <ResponsiveContainer width="100%" height={300}>
        <ComposedChart data={chartData} margin={{ top: 8, right: 16, bottom: 8, left: 0 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#2a2a3a" />
          <XAxis dataKey="ts" tick={{ fontSize: 10, fill: "#aaa" }} interval="preserveStartEnd" />
          <YAxis
            domain={[0, Math.ceil(capacityMw * 1.05)]}
            tick={{ fontSize: 10, fill: "#aaa" }}
            label={{ value: "MW", angle: -90, position: "insideLeft", fill: "#aaa", fontSize: 11 }}
          />
          <Tooltip
            contentStyle={{ background: "#1e1e2e", border: "1px solid #444", borderRadius: 8 }}
            labelStyle={{ color: "#ccc" }}
            itemStyle={{ color: "#ccc" }}
          />
          <Legend wrapperStyle={{ fontSize: 12 }} />
          {/* Uncertainty band */}
          <Area
            dataKey="band_high"
            stroke="none"
            fill="#f59e0b"
            fillOpacity={0.15}
            name="P90 (upper)"
            legendType="none"
          />
          <Area
            dataKey="band_low"
            stroke="none"
            fill="#1e1e2e"
            fillOpacity={1}
            name="P10 (lower)"
            legendType="none"
          />
          <Line dataKey="band_high" stroke="#f59e0b" strokeWidth={1} dot={false} name="P90" strokeDasharray="4 2" />
          <Line dataKey="band_low" stroke="#f59e0b" strokeWidth={1} dot={false} name="P10" strokeDasharray="4 2" />
          {/* P50 central forecast */}
          <Line dataKey="p50" stroke="#22d3ee" strokeWidth={2} dot={false} name="P50 (forecast)" />
          {/* Historical actuals overlay */}
          {history && history.length > 0 && (
            <Line
              dataKey="actual"
              stroke="#22c55e"
              strokeWidth={2}
              dot={false}
              name="Actual (history)"
              connectNulls={false}
            />
          )}
        </ComposedChart>
      </ResponsiveContainer>
      <ReliabilityTimeline data={data} capacityMw={capacityMw} />
    </div>
  );
}
