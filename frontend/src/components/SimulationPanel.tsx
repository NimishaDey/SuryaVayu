import { useState } from "react";

export interface SimulationFlags {
  remove_weather_feed: boolean;
  inject_curtailment: boolean;
  simulate_storm: boolean;
  add_sensor_anomaly: boolean;
}

export const DEFAULT_SIMULATION: SimulationFlags = {
  remove_weather_feed: false,
  inject_curtailment: false,
  simulate_storm: false,
  add_sensor_anomaly: false,
};

interface SimToggle {
  key: keyof SimulationFlags;
  label: string;
  icon: string;
  description: string;
  effect: string;
  color: string;
}

const TOGGLES: SimToggle[] = [
  {
    key: "remove_weather_feed",
    label: "Remove weather feed",
    icon: "🌐",
    description: "Severs all meteorological inputs (GHI / wind speed / temperature)",
    effect: "LOW confidence · Fallback activated",
    color: "#ef4444",
  },
  {
    key: "inject_curtailment",
    label: "Inject curtailment",
    icon: "🔌",
    description: "Grid operator caps generation at 65% of rated capacity",
    effect: "P50 / P90 hard-capped · Revenue impact visible",
    color: "#f59e0b",
  },
  {
    key: "simulate_storm",
    label: "Simulate storm",
    icon: "⛈",
    description: "Solar: near-total cloud cover. Wind: above cut-out speed",
    effect: "LOW confidence · Max uncertainty bands",
    color: "#818cf8",
  },
  {
    key: "add_sensor_anomaly",
    label: "Add sensor anomaly",
    icon: "📡",
    description: "Injects 22% drop-outs and 5% spike outliers into sensor stream",
    effect: "MEDIUM/LOW confidence · Wider bands",
    color: "#22d3ee",
  },
];

interface Props {
  flags: SimulationFlags;
  onChange: (flags: SimulationFlags) => void;
}

export function SimulationPanel({ flags, onChange }: Props) {
  const [expanded, setExpanded] = useState(true);

  const activeCount = Object.values(flags).filter(Boolean).length;

  function toggle(key: keyof SimulationFlags) {
    onChange({ ...flags, [key]: !flags[key] });
  }

  function resetAll() {
    onChange({ ...DEFAULT_SIMULATION });
  }

  return (
    <div className={`sim-panel ${activeCount > 0 ? "sim-panel--active" : ""}`}>
      <button
        className="sim-panel__header"
        onClick={() => setExpanded((v) => !v)}
        aria-expanded={expanded}
      >
        <span className="sim-panel__title">
          <span className="sim-panel__icon">⚡</span>
          Failure Simulation
          {activeCount > 0 && (
            <span className="sim-panel__badge">{activeCount} active</span>
          )}
        </span>
        <span className="sim-panel__chevron">{expanded ? "▲" : "▼"}</span>
      </button>

      {expanded && (
        <div className="sim-panel__body">
          <p className="sim-panel__hint">
            Toggle failure modes to watch confidence drop, bands widen, and
            fallbacks activate in real-time.
          </p>

          <div className="sim-panel__toggles">
            {TOGGLES.map((t) => (
              <label
                key={t.key}
                className={`sim-toggle ${flags[t.key] ? "sim-toggle--on" : ""}`}
                style={
                  flags[t.key]
                    ? ({ "--sim-color": t.color } as React.CSSProperties)
                    : undefined
                }
              >
                <div className="sim-toggle__left">
                  <span className="sim-toggle__icon">{t.icon}</span>
                  <div>
                    <div className="sim-toggle__label">{t.label}</div>
                    <div className="sim-toggle__desc">{t.description}</div>
                    {flags[t.key] && (
                      <div className="sim-toggle__effect">↳ {t.effect}</div>
                    )}
                  </div>
                </div>
                <input
                  type="checkbox"
                  className="sim-toggle__cb"
                  checked={flags[t.key]}
                  onChange={() => toggle(t.key)}
                />
                <span className="sim-toggle__switch" aria-hidden />
              </label>
            ))}
          </div>

          {activeCount > 0 && (
            <button className="sim-panel__reset" onClick={resetAll}>
              ✕ Reset all
            </button>
          )}
        </div>
      )}
    </div>
  );
}
