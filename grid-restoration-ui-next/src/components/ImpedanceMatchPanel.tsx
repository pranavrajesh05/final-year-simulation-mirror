"use client";

import React from "react";
import Link from "next/link";
import type { ProxySelection, Mapping } from "@/lib/api";

interface Props {
  selection: ProxySelection;
  mapping?: Mapping | null;
  feederNames?: Record<string, string>;
}

const MONO = "ui-monospace, SFMono-Regular, Menlo, monospace";

function Cell({ label, value, tone }: { label: string; value: React.ReactNode; tone?: string }) {
  return (
    <div style={{ minWidth: 92 }}>
      <div style={{ fontSize: 9, fontWeight: 700, color: "var(--text-faint)", textTransform: "uppercase", letterSpacing: "0.06em" }}>
        {label}
      </div>
      <div style={{ fontFamily: MONO, fontSize: 14, fontWeight: 800, color: tone ?? "var(--text)", marginTop: 2 }}>
        {value}
      </div>
    </div>
  );
}

export default function ImpedanceMatchPanel({ selection, mapping, feederNames = {} }: Props) {
  const target = selection.target_x_pu;
  const proxy = mapping?.proxy_mean_x_pu ?? null;
  const err = mapping?.x_pu_abs_error ?? (target != null && proxy != null ? Math.abs(proxy - target) : null);
  const relErr = err != null && target ? err / target : null;
  const errTone = relErr == null ? undefined : relErr <= 1 ? "#10B981" : relErr <= 3 ? "#F59E0B" : "#EF4444";
  const relation = mapping?.pair_relation ?? "—";
  const relTone = relation === "parallel" ? "#10B981" : "#F59E0B";

  return (
    <div style={{ border: "1px solid var(--border)", borderRadius: 8, padding: "10px 14px", marginBottom: 12, background: "#FFFFFF" }}>
      <div style={{ display: "flex", gap: 22, flexWrap: "wrap", alignItems: "flex-start" }}>
        <Cell label="Target X (KSEB)" value={target != null ? `${target.toFixed(6)} pu` : "n/a"} />
        <Cell label="Proxy X" value={proxy != null ? `${proxy.toFixed(6)} pu` : "n/a"} />
        <Cell label="|ΔX|" value={err != null ? err.toFixed(6) : "n/a"} tone={errTone} />
        <Cell label="ΔX / target" value={relErr != null ? `${(relErr * 100).toFixed(0)}%` : "n/a"} tone={errTone} />
        <Cell label="Pair relation" value={relation} tone={relTone} />
        <Cell label="Base" value="100 MVA" />
        <div style={{ marginLeft: "auto", fontSize: 10, color: "var(--text-faint)", maxWidth: 220, textAlign: "right" }}>
          {selection.impedance_source}
          <Link href="/exhibit/cea" style={{ display: "block", color: "var(--primary)", textDecoration: "none", fontWeight: 700, marginTop: 2 }}>
            Constants table &rarr;
          </Link>
        </div>
      </div>

      {selection.feeder_impedances?.length > 0 && (
        <table style={{ width: "100%", borderCollapse: "collapse", marginTop: 10, fontSize: 11 }}>
          <thead>
            <tr style={{ color: "var(--text-faint)", textAlign: "left" }}>
              {["Feeder", "kV", "Length km", "Conductor", "R pu", "X pu", "B pu", "CEA row"].map((h) => (
                <th key={h} style={{ fontWeight: 700, fontSize: 9, textTransform: "uppercase", letterSpacing: "0.06em", padding: "4px 8px 4px 0", borderBottom: "1px solid var(--border)" }}>
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {selection.feeder_impedances.map((f) => (
              <tr key={f.asset_id}>
                <td style={{ padding: "5px 8px 5px 0", fontWeight: 600 }}>
                  {feederNames[f.asset_id] ?? f.asset_id.split(".").pop()}
                </td>
                <td style={{ padding: "5px 8px 5px 0", fontFamily: MONO }}>{f.voltage_kv ?? "—"}</td>
                <td style={{ padding: "5px 8px 5px 0", fontFamily: MONO }}>{f.length_km?.toFixed(1) ?? "—"}</td>
                <td style={{ padding: "5px 8px 5px 0" }}>{f.conductor ?? "—"}</td>
                <td style={{ padding: "5px 8px 5px 0", fontFamily: MONO }}>{f.r_pu?.toExponential(3) ?? "—"}</td>
                <td style={{ padding: "5px 8px 5px 0", fontFamily: MONO, fontWeight: 800 }}>{f.x_pu?.toFixed(6) ?? "—"}</td>
                <td style={{ padding: "5px 8px 5px 0", fontFamily: MONO }}>{f.b_pu?.toExponential(3) ?? "—"}</td>
                <td style={{ padding: "5px 8px 5px 0" }}>
                  <span style={{ fontSize: 9, fontWeight: 700, padding: "1px 5px", borderRadius: 3, textTransform: "uppercase",
                    background: f.cea_derived ? "#FEF3C7" : "#D1FAE5", color: f.cea_derived ? "#92400E" : "#065F46" }}>
                    {f.cea_derived ? "rescaled" : "published"}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
