import type { HourlyPoint } from "../api/client";

type RiskLevel = "HIGH" | "MEDIUM" | "LOW";

interface RiskMetrics {
  undergenRisk: RiskLevel;
  undergenDetail: string;
  reserveMw: number;
  reserveDetail: string;
  rampSeverity: RiskLevel;
  rampDetail: string;
  schedulingConfidence: RiskLevel;
  schedulingDetail: string;
}

const RISK_COLOR: Record<RiskLevel, string> = {
  HIGH:   "#ef4444",
  MEDIUM: "#f59e0b",
  LOW:    "#22c55e",
};

const RISK_BG: Record<RiskLevel, string> = {
  HIGH:   "#ef444418",
  MEDIUM: "#f59e0b14",
  LOW:    "#22c55e12",
};

function computeRisk(data: HourlyPoint[], capacityMw: number): RiskMetrics {
  // Daytime points only (p90 >= 1% of capacity)
  const day = data.filter((pt) => pt.p90 >= capacityMw * 0.01);

  // ── Under-generation risk ──────────────────────────────────────────────
  // Average downside band (P50 - P10) relative to capacity
  const avgDownside =
    day.length > 0
      ? day.reduce((s, pt) => s + (pt.p50 - pt.p10), 0) / day.length / capacityMw
      : 0;

  let undergenRisk: RiskLevel;
  if (avgDownside > 0.22) undergenRisk = "HIGH";
  else if (avgDownside > 0.10) undergenRisk = "MEDIUM";
  else undergenRisk = "LOW";

  const undergenDetail =
    undergenRisk === "HIGH"
      ? "Significant chance of shortfall vs P50 schedule — reduce dispatch"
      : undergenRisk === "MEDIUM"
        ? "Moderate downside risk — monitor closely"
        : "P50 schedule is safe to commit";

  // ── Reserve suggestion ─────────────────────────────────────────────────
  // 95th-percentile of per-hour (P50 - P10), rounded up to nearest 5 MW
  const downsides = day.map((pt) => pt.p50 - pt.p10).sort((a, b) => a - b);
  const p95idx = Math.floor(downsides.length * 0.95);
  const rawReserve = downsides[p95idx] ?? downsides[downsides.length - 1] ?? 0;
  const reserveMw = Math.ceil(rawReserve / 5) * 5;

  const reserveDetail =
    reserveMw === 0
      ? "No additional spinning reserve required"
      : `Hold ${reserveMw} MW spinning reserve to cover P10→P50 gap`;

  // ── Ramp severity ──────────────────────────────────────────────────────
  let maxRamp = 0;
  let maxRampMw = 0;
  let maxRampTime = "";
  for (let i = 1; i < data.length; i++) {
    const ramp = Math.abs(data[i].p50 - data[i - 1].p50);
    if (ramp > maxRampMw) {
      maxRampMw = ramp;
      maxRamp = ramp / capacityMw;
      maxRampTime = data[i].timestamp.slice(11, 16);
    }
  }

  let rampSeverity: RiskLevel;
  if (maxRamp > 0.22) rampSeverity = "HIGH";
  else if (maxRamp > 0.10) rampSeverity = "MEDIUM";
  else rampSeverity = "LOW";

  const rampDetail =
    rampSeverity === "HIGH"
      ? `~${Math.round(maxRampMw)} MW/h peak ramp at ${maxRampTime} — fast-response reserve needed`
      : rampSeverity === "MEDIUM"
        ? `~${Math.round(maxRampMw)} MW/h peak ramp at ${maxRampTime} — monitor unit loading`
        : "No significant ramp events expected";

  // ── Scheduling confidence ──────────────────────────────────────────────
  // Composite: HIGH only if both under-gen risk and ramp are LOW
  let schedulingConfidence: RiskLevel;
  if (undergenRisk === "HIGH" || rampSeverity === "HIGH") schedulingConfidence = "HIGH";
  else if (undergenRisk === "MEDIUM" || rampSeverity === "MEDIUM") schedulingConfidence = "MEDIUM";
  else schedulingConfidence = "LOW";

  // Invert for display (HIGH risk → LOW confidence)
  const confDisplay: Record<RiskLevel, RiskLevel> = { HIGH: "LOW", MEDIUM: "MEDIUM", LOW: "HIGH" };
  const confColor: Record<RiskLevel, RiskLevel> = { HIGH: "HIGH", MEDIUM: "MEDIUM", LOW: "LOW" };
  const displayConf = confDisplay[schedulingConfidence];
  const displayConfColor = confColor[displayConf];

  const schedulingDetail =
    displayConf === "HIGH"
      ? "Forecast stable — safe to commit full schedule to grid"
      : displayConf === "MEDIUM"
        ? "Some uncertainty — partial commitment recommended"
        : "High forecast risk — conservative schedule advised";

  return {
    undergenRisk,
    undergenDetail,
    reserveMw,
    reserveDetail,
    rampSeverity,
    rampDetail,
    schedulingConfidence: displayConfColor,
    schedulingDetail,
  };
}

interface RowProps {
  label: string;
  value: string;
  level: RiskLevel;
  detail: string;
}

function RiskRow({ label, value, level, detail }: RowProps) {
  return (
    <div className="risk-row" style={{ background: RISK_BG[level] }}>
      <div className="risk-row-left">
        <div className="risk-label">{label}</div>
        <div className="risk-detail">{detail}</div>
      </div>
      <div
        className="risk-badge"
        style={{ color: RISK_COLOR[level], borderColor: RISK_COLOR[level] + "55" }}
      >
        {value}
      </div>
    </div>
  );
}

interface Props {
  data: HourlyPoint[];
  capacityMw: number;
}

export function OperationalRisk({ data, capacityMw }: Props) {
  if (!data || data.length === 0) return null;

  const m = computeRisk(data, capacityMw);

  return (
    <div className="chart-card operational-risk">
      <div className="chart-title">Grid Operator Impact</div>
      <div className="risk-subtitle">
        Derived from P10/P50/P90 quantile spread — for dispatch &amp; reserve planning
      </div>
      <div className="risk-grid">
        <RiskRow
          label="Under-generation Risk"
          value={m.undergenRisk}
          level={m.undergenRisk}
          detail={m.undergenDetail}
        />
        <RiskRow
          label="Reserve Suggestion"
          value={m.reserveMw > 0 ? `+${m.reserveMw} MW` : "None"}
          level={m.reserveMw > 20 ? "HIGH" : m.reserveMw > 8 ? "MEDIUM" : "LOW"}
          detail={m.reserveDetail}
        />
        <RiskRow
          label="Expected Ramp Severity"
          value={m.rampSeverity}
          level={m.rampSeverity}
          detail={m.rampDetail}
        />
        <RiskRow
          label="Scheduling Confidence"
          value={m.schedulingConfidence}
          level={m.schedulingConfidence}
          detail={m.schedulingDetail}
        />
      </div>
    </div>
  );
}
