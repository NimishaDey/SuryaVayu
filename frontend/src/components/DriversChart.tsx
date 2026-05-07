import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid } from "recharts";
import type { DriverInfo } from "../api/client";

interface Props {
  drivers: DriverInfo[];
}

export function DriversChart({ drivers }: Props) {
  if (drivers.length === 0) return <p className="muted">No driver data available.</p>;

  const data = drivers
    .slice(0, 8)
    .map((d) => ({ feature: d.feature.replace(/_/g, " "), importance: +d.importance.toFixed(4) }));

  return (
    <div className="chart-card">
      <h3>Top Forecast Drivers (SHAP)</h3>
      <ResponsiveContainer width="100%" height={220}>
        <BarChart layout="vertical" data={data} margin={{ top: 4, right: 16, left: 60, bottom: 4 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#2a2a3a" horizontal={false} />
          <XAxis type="number" tick={{ fontSize: 10, fill: "#aaa" }} />
          <YAxis type="category" dataKey="feature" tick={{ fontSize: 10, fill: "#ccc" }} width={120} />
          <Tooltip
            contentStyle={{ background: "#1e1e2e", border: "1px solid #444", borderRadius: 8 }}
            labelStyle={{ color: "#ccc" }}
          />
          <Bar dataKey="importance" fill="#818cf8" radius={[0, 4, 4, 0]} name="Mean |SHAP|" />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
