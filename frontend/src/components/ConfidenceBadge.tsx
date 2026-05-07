interface Props {
  confidence: "HIGH" | "MEDIUM" | "LOW";
  fallbackUsed: boolean;
  fallbackStrategy: string | null;
}

const COLOR_MAP = {
  HIGH: "#22c55e",
  MEDIUM: "#f59e0b",
  LOW: "#ef4444",
};

export function ConfidenceBadge({ confidence, fallbackUsed, fallbackStrategy }: Props) {
  return (
    <div className="confidence-row">
      <span
        className="badge"
        style={{ background: COLOR_MAP[confidence], color: "#0f0f1a", fontWeight: 700 }}
      >
        {confidence} CONFIDENCE
      </span>
      {fallbackUsed && (
        <span className="badge badge-fallback">
          FALLBACK: {fallbackStrategy?.toUpperCase() ?? "UNKNOWN"}
        </span>
      )}
    </div>
  );
}
