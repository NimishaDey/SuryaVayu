import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { fetchHealth } from "../api/client";

function useElapsedLabel(ts: number | null): string {
  const [label, setLabel] = useState("—");

  useEffect(() => {
    if (ts === null) return;
    const tick = () => {
      const secs = Math.floor((Date.now() - ts) / 1000);
      if (secs < 60) setLabel(`${secs}s ago`);
      else setLabel(`${Math.floor(secs / 60)} min ago`);
    };
    tick();
    const id = setInterval(tick, 10_000);
    return () => clearInterval(id);
  }, [ts]);

  return label;
}

export function SystemStatus() {
  const lastUpdateRef = useRef<number | null>(null);
  const [lastUpdateTs, setLastUpdateTs] = useState<number | null>(null);

  const { data, isError, isFetching } = useQuery({
    queryKey: ["health"],
    queryFn: fetchHealth,
    refetchInterval: 30_000,
    retry: 1,
  });

  useEffect(() => {
    if (data && !isFetching) {
      const now = Date.now();
      lastUpdateRef.current = now;
      setLastUpdateTs(now);
    }
  }, [data, isFetching]);

  const apiOk = !!data && !isError;
  const feedOk = apiOk && (data.loaded_models ?? 0) > 0;
  const elapsed = useElapsedLabel(lastUpdateTs);

  return (
    <div className="sys-status">
      <span className={`sys-dot ${apiOk ? "sys-dot--ok" : "sys-dot--err"}`} />
      <span className="sys-label">API {apiOk ? "Healthy" : "Unreachable"}</span>

      <span className="sys-sep" />

      <span className={`sys-dot ${feedOk ? "sys-dot--ok" : "sys-dot--warn"}`} />
      <span className="sys-label">
        Data Feed {feedOk ? "Active" : apiOk ? "No Models" : "Unknown"}
      </span>

      <span className="sys-sep" />

      <span className="sys-label sys-label--muted">
        Last Update: {lastUpdateTs ? elapsed : "—"}
      </span>
    </div>
  );
}
