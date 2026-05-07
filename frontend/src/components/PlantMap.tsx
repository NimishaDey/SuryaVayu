import { useMemo } from "react";
import { MapContainer, TileLayer, Marker, Circle, Tooltip } from "react-leaflet";
import L from "leaflet";
import type { Asset, ForecastResponse } from "../api/client";

interface Props {
  assets: Asset[];
  selectedPlant: string | null;
  onSelectPlant: (plantId: string) => void;
  forecast?: ForecastResponse;
}

// Karnataka geographic center
const KA_CENTER: [number, number] = [14.8, 75.8];
const KA_ZOOM = 7;

function getForecastIntensity(forecast: ForecastResponse): number {
  const pt = forecast.forecast[0];
  if (!pt) return 0.5;
  return Math.min(1, Math.max(0.15, pt.p50 / forecast.capacity_mw));
}

function getForecastUncertainty(forecast: ForecastResponse): number {
  const pt = forecast.forecast[0];
  if (!pt) return 0.25;
  return Math.min(1, Math.max(0, (pt.p90 - pt.p10) / forecast.capacity_mw));
}

function makePlantIcon(
  asset: Asset,
  selected: boolean,
  intensity: number,
  uncertainty: number,
): L.DivIcon {
  const isSolar = asset.asset_type === "solar";
  const sz = selected ? 84 : 56;
  const shortName = asset.name.split(" ")[0];

  // Wind stream particles — 4 directions, biased toward NE (SW monsoon outflow)
  const windStream = isSolar
    ? ""
    : `<div class="ka-wind-stream">
        <div class="ka-wsp" style="--wr:40deg;  --wsd:0s"></div>
        <div class="ka-wsp" style="--wr:55deg;  --wsd:0.35s"></div>
        <div class="ka-wsp" style="--wr:25deg;  --wsd:0.7s"></div>
        <div class="ka-wsp" style="--wr:45deg;  --wsd:1.05s"></div>
      </div>`;

  const html = `
    <div class="ka-plant ${isSolar ? "ka-solar" : "ka-wind"}${selected ? " ka-sel" : ""}"
         style="--sz:${sz}px; --int:${intensity.toFixed(3)}; --unc:${uncertainty.toFixed(3)}; width:${sz}px; height:${sz}px">
      <div class="ka-halo"></div>
      <div class="ka-ring-pulse"></div>
      ${windStream}
      <div class="ka-core">
        <span class="ka-icon">${isSolar ? "☀" : "⟳"}</span>
      </div>
      <span class="ka-label">${shortName}</span>
      <span class="ka-mw-label">${asset.capacity_mw}MW</span>
    </div>`;

  return L.divIcon({
    html,
    className: "",
    iconSize: [sz, sz],
    iconAnchor: [sz / 2, sz / 2],
  });
}

// Subtle cloud drifters for atmospheric depth
const CLOUDS: { pos: [number, number]; sz: number; delay: number; spd: number }[] = [
  { pos: [13.6, 74.8], sz: 44, delay: 0,   spd: 28 },
  { pos: [15.1, 75.6], sz: 30, delay: 4,   spd: 22 },
  { pos: [16.5, 76.3], sz: 36, delay: 9,   spd: 32 },
  { pos: [14.2, 77.0], sz: 24, delay: 2,   spd: 19 },
  { pos: [17.2, 75.1], sz: 40, delay: 13,  spd: 25 },
];

function makeCloudIcon(sz: number, delay: number, spd: number): L.DivIcon {
  const html = `<div class="ka-cloud" style="--csz:${sz}px; --cdel:${delay}s; --cspd:${spd}s"></div>`;
  return L.divIcon({
    html,
    className: "",
    iconSize: [sz * 2.8, sz],
    iconAnchor: [sz * 1.4, sz / 2],
  });
}

export function PlantMap({ assets, selectedPlant, onSelectPlant, forecast }: Props) {
  const intensity    = forecast ? getForecastIntensity(forecast)    : 0.5;
  const uncertainty  = forecast ? getForecastUncertainty(forecast)  : 0.2;

  const selectedAsset = assets.find((a) => a.plant_id === selectedPlant);
  // Uncertainty halo radius in meters (max 55 km at 100% spread)
  const haloRadiusM = selectedAsset ? uncertainty * 55_000 : 0;

  const cloudIcons = useMemo(
    () => CLOUDS.map((c) => makeCloudIcon(c.sz, c.delay, c.spd)),
    [],
  );

  const plantMarkers = useMemo(
    () =>
      assets.map((a) => ({
        asset: a,
        icon: makePlantIcon(
          a,
          a.plant_id === selectedPlant,
          a.plant_id === selectedPlant ? intensity : 0.55,
          a.plant_id === selectedPlant ? uncertainty : 0.2,
        ),
      })),
    [assets, selectedPlant, intensity, uncertainty],
  );

  const forecastPt = forecast?.forecast[0];

  return (
    <div className="chart-card ka-map-card">
      {/* Header bar */}
      <div className="ka-map-header">
        <span className="ka-map-title">Karnataka Grid — Live Forecast</span>
        <span className="ka-map-legend">
          <span className="ka-legend-solar">●</span>&nbsp;Solar&ensp;
          <span className="ka-legend-wind">●</span>&nbsp;Wind&ensp;·&ensp;click to select
        </span>
      </div>

      {/* Map wrapper with stats overlay */}
      <div className="ka-map-wrap">
        <MapContainer
          center={KA_CENTER}
          zoom={KA_ZOOM}
          style={{ width: "100%", height: "100%" }}
          zoomControl={false}
          attributionControl={false}
        >
          {/* CartoDB Dark Matter tiles — perfect for control-center aesthetic */}
          <TileLayer
            url="https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png"
            attribution='&copy; <a href="https://carto.com/">CARTO</a>'
          />

          {/* Atmospheric cloud drifters (non-interactive) */}
          {CLOUDS.map((c, i) => (
            <Marker
              key={`cloud-${i}`}
              position={c.pos}
              icon={cloudIcons[i]}
              interactive={false}
            />
          ))}

          {/* Geo-accurate uncertainty halo for the selected plant */}
          {selectedAsset && haloRadiusM > 500 && (
            <Circle
              center={[selectedAsset.latitude, selectedAsset.longitude]}
              radius={haloRadiusM}
              pathOptions={{
                color:       selectedAsset.asset_type === "solar" ? "#f59e0b" : "#818cf8",
                fillColor:   selectedAsset.asset_type === "solar" ? "#f59e0b" : "#818cf8",
                fillOpacity: 0.055,
                weight:      1,
                opacity:     0.45,
                dashArray:   "5 7",
              }}
              interactive={false}
            />
          )}

          {/* Plant markers */}
          {plantMarkers.map(({ asset, icon }) => (
            <Marker
              key={asset.plant_id}
              position={[asset.latitude, asset.longitude]}
              icon={icon}
              eventHandlers={{ click: () => onSelectPlant(asset.plant_id) }}
            >
              <Tooltip direction="top" offset={[0, -20]} opacity={0.97}>
                <div style={{ lineHeight: 1.65, minWidth: 130 }}>
                  <strong>{asset.name}</strong><br />
                  {asset.capacity_mw} MW · {asset.asset_type}<br />
                  <span style={{ color: "#94a3b8", fontSize: 11 }}>
                    {asset.latitude}°N · {asset.longitude}°E · {asset.elevation} m asl
                  </span>
                  {asset.plant_id === selectedPlant && forecastPt && (
                    <>
                      <br />
                      <span style={{ color: "#22d3ee", fontWeight: 700 }}>
                        P50 {forecastPt.p50.toFixed(1)} MW
                      </span>
                      <span style={{ color: "#94a3b8", fontSize: 11 }}>
                        &ensp;[{forecastPt.p10.toFixed(1)}–{forecastPt.p90.toFixed(1)}]
                      </span>
                    </>
                  )}
                </div>
              </Tooltip>
            </Marker>
          ))}
        </MapContainer>

        {/* Live stats overlay (bottom-left corner of map) */}
        <div className="ka-stats-overlay">
          {selectedAsset && forecastPt ? (
            <>
              <div className="ka-stat">
                <span className="ka-stat-val">{forecastPt.p50.toFixed(0)}</span>
                <span className="ka-stat-unit">MW P50</span>
              </div>
              <div className="ka-stat-sep" />
              <div className="ka-stat">
                <span className="ka-stat-val">
                  {(forecastPt.p90 - forecastPt.p10).toFixed(0)}
                </span>
                <span className="ka-stat-unit">MW spread</span>
              </div>
              <div className="ka-stat-sep" />
              <div className={`ka-conf-pill ka-conf-${forecast!.confidence.toLowerCase()}`}>
                {forecast!.confidence}
              </div>
            </>
          ) : (
            <span className="ka-stat-hint">Click a plant to load live forecast</span>
          )}
        </div>
      </div>
    </div>
  );
}
