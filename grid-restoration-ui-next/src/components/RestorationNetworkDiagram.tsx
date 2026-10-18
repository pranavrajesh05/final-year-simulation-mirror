"use client";

/**
 * Schematic (not geographic) network diagram for the affected KSEB corridor.
 * Shows only the flood-exposed lines and their endpoint substations as a clean
 * node-link diagram, coloured by simulation status at the current playback step.
 *
 * Why schematic? The actual 400 kV feeders span 90–130 km across Kerala — a
 * geographic projection produces long diagonal lines that fill the whole canvas
 * and overlap every label. A schematic layout makes the status legible.
 */

import React, { useMemo } from "react";
import type { GeoFeatureCollection, NetworkSnapshot, MappingBatch, FloodSubstation } from "@/lib/api";

interface Props {
  exposure: GeoFeatureCollection;
  snapshot: NetworkSnapshot | null;
  batch: MappingBatch | null;
  currentStep?: number;
  totalSteps?: number;
  substations?: FloodSubstation[];
}

const VOLTAGE_COLOR: Record<string, string> = {
  "400": "#DC2626", "320": "#EA580C", "220": "#D97706",
  "110": "#16A34A", "66": "#2563EB", "33": "#7C3AED",
};

function lineStatus(
  proxyLineId: number | undefined,
  snapshot: NetworkSnapshot | null,
): "out" | "high" | "active" | "unknown" {
  if (proxyLineId == null || !snapshot) return "unknown";
  const l = snapshot.lines.find((x) => x.id === proxyLineId);
  if (!l) return "unknown";
  if (!l.in_service) return "out";
  const loading = (l as { loading_percent?: number }).loading_percent ?? null;
  if (loading != null && loading > 80) return "high";
  return "active";
}

const STATUS_COLOR = { out: "#EF4444", high: "#F59E0B", active: "#10B981", unknown: "#9CA3AF" };
const STATUS_LABEL = { out: "OUT", high: "HIGH LOAD", active: "ACTIVE", unknown: "—" };

export default function RestorationNetworkDiagram({ exposure, snapshot, batch, currentStep, totalSteps, substations = [] }: Props) {
  // Extract only the corridor lines from the current mapping
  const corridorLines = useMemo(() => {
    if (!batch?.mappings?.length) return [];
    const mapping = batch.mappings[0]; // diagram always shows first mapping's corridor
    return mapping.source_asset_ids.map((assetId, i) => {
      const feature = (exposure.features ?? []).find((f) => String(f.properties?.asset_id) === assetId);
      const props = feature?.properties ?? {};
      const proxyId = mapping.proxy_line_ids[i];
      return {
        assetId,
        name: String(props.name ?? assetId),
        voltage: String(props.voltage_kv ?? ""),
        feederCode: String(props.feeder_code ?? ""),
        lengthKm: props.length_km ? Number(props.length_km).toFixed(1) : null,
        proxyId,
        proxyName: mapping.proxy_descriptors?.[i]?.name ?? `L${proxyId}`,
        ratingMva: mapping.proxy_descriptors?.[i]?.rating_mva ?? null,
        fromBus: mapping.proxy_descriptors?.[i]?.from_bus ?? null,
        toBus: mapping.proxy_descriptors?.[i]?.to_bus ?? null,
        status: lineStatus(proxyId, snapshot),
      };
    });
  }, [batch, exposure, snapshot]);

  if (corridorLines.length === 0) {
    return (
      <div style={{ height: 200, display: "flex", alignItems: "center", justifyContent: "center", color: "#9CA3AF", fontSize: 12, background: "#F9FAFB", borderRadius: 8, border: "1px solid #E5E7EB" }}>
        Run simulation to see network status
      </div>
    );
  }

  const W = 480, H = 240;
  const n = corridorLines.length;
  // Lay out lines vertically — each line gets a horizontal row
  const rowH = Math.min(70, (H - 40) / n);
  const nodeR = 16;
  const fromX = 80, toX = W - 80;

  // Determine unique endpoints (from/to bus IDs)
  const allBuses = new Set(corridorLines.flatMap((l) => [l.fromBus, l.toBus].filter(Boolean)));

  const sortedSubs = useMemo(
    () => [...substations].sort((a, b) => (b.voltage_kv ?? 0) - (a.voltage_kv ?? 0)),
    [substations],
  );

  return (
    <div style={{ position: "relative" }}>
      {currentStep !== undefined && totalSteps !== undefined && (
        <div style={{ fontSize: 11, color: "#9CA3AF", marginBottom: 4, textAlign: "right" }}>
          Step {currentStep} / {totalSteps}
        </div>
      )}
      <svg viewBox={`0 0 ${W} ${H}`} width="100%" style={{ background: "#F8FAFC", borderRadius: 8, border: "1px solid #E5E7EB" }}>
        {corridorLines.map((line, i) => {
          const cy = 30 + i * rowH + rowH / 2;
          const color = STATUS_COLOR[line.status];
          const vColor = VOLTAGE_COLOR[line.voltage] ?? "#6B7280";
          const isOut = line.status === "out";

          return (
            <g key={line.assetId}>
              {/* FROM node */}
              <circle cx={fromX} cy={cy} r={nodeR} fill="white" stroke={vColor} strokeWidth={2} />
              <text x={fromX} y={cy + 4} textAnchor="middle" fontSize={9} fontWeight="700" fill={vColor}>
                {line.fromBus != null ? `B${line.fromBus}` : "SRC"}
              </text>

              {/* Line */}
              <line
                x1={fromX + nodeR} y1={cy}
                x2={toX - nodeR} y2={cy}
                stroke={isOut ? "#FCA5A5" : "#E5E7EB"} strokeWidth={8}
              />
              <line
                x1={fromX + nodeR} y1={cy}
                x2={toX - nodeR} y2={cy}
                stroke={color} strokeWidth={4}
                strokeDasharray={isOut ? "10 5" : undefined}
              />

              {/* TO node */}
              <circle cx={toX} cy={cy} r={nodeR} fill="white" stroke={vColor} strokeWidth={2} />
              <text x={toX} y={cy + 4} textAnchor="middle" fontSize={9} fontWeight="700" fill={vColor}>
                {line.toBus != null ? `B${line.toBus}` : "DST"}
              </text>

              {/* Line label above */}
              <text x={(fromX + toX) / 2} y={cy - 14} textAnchor="middle" fontSize={9} fontWeight="700" fill={color}>
                {line.name.length > 32 ? line.name.slice(0, 30) + "…" : line.name}
              </text>

              {/* Status + proxy below */}
              <text x={(fromX + toX) / 2} y={cy + 16} textAnchor="middle" fontSize={8} fill="#6B7280">
                {line.voltage} kV · {line.feederCode}{line.lengthKm ? ` · ${line.lengthKm} km` : ""}
                {" · proxy "}{line.proxyName}
                {line.ratingMva ? ` (${line.ratingMva} MVA)` : ""}
              </text>

              {/* Status badge */}
              <rect x={(fromX + toX) / 2 + 60} y={cy - 8} width={50} height={16} rx={4} fill={color + "22"} stroke={color} strokeWidth={1} />
              <text x={(fromX + toX) / 2 + 85} y={cy + 4} textAnchor="middle" fontSize={8} fontWeight="800" fill={color}>
                {STATUS_LABEL[line.status]}
              </text>
            </g>
          );
        })}

        {/* Legend */}
        {(["active", "high", "out"] as const).map((s, i) => (
          <g key={s} transform={`translate(${8 + i * 100}, ${H - 14})`}>
            <line x1={0} y1={0} x2={14} y2={0} stroke={STATUS_COLOR[s]} strokeWidth={3} strokeDasharray={s === "out" ? "4 3" : undefined} />
            <text x={18} y={4} fontSize={8} fill="#6B7280">{STATUS_LABEL[s]}</text>
          </g>
        ))}
      </svg>
      {/* Flood-exposed substations panel */}
      {sortedSubs.length > 0 && (
        <div style={{ marginTop: 10 }}>
          <div style={{ fontSize: 10, fontWeight: 700, color: "#DC2626", textTransform: "uppercase", letterSpacing: "0.06em", marginBottom: 5 }}>
            ⚠ Flood-exposed Substations ({sortedSubs.length}) — require restoration
          </div>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 5 }}>
            {sortedSubs.map((sub) => {
              const vkv = String(sub.voltage_kv ?? "");
              const color = VOLTAGE_COLOR[vkv] ?? "#DC2626";
              const isRestored = currentStep !== undefined && currentStep > 0;
              return (
                <div key={sub.asset_id} style={{
                  background: isRestored ? "#F0FDF4" : "#FFF1F2",
                  border: `1.5px solid ${color}44`,
                  borderLeft: `3px solid ${isRestored ? "#10B981" : color}`,
                  borderRadius: 5, padding: "4px 8px",
                }}>
                  <div style={{ fontSize: 10, fontWeight: 700, color: "var(--text, #111)" }}>{sub.name}</div>
                  <div style={{ fontSize: 9, color }}>
                    {vkv} kV · {sub.asset_role.replace(/_/g, " ")}
                    {isRestored ? <span style={{ color: "#10B981", fontWeight: 700 }}> ✓</span> : <span style={{ color: "#EF4444" }}> ⚠ flooded</span>}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
