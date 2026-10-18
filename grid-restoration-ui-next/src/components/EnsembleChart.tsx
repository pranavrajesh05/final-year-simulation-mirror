"use client";

import React, { useEffect, useRef } from "react";
import type { EnsembleSummary } from "@/lib/api";

declare global {
  interface Window {
    Plotly: typeof import("plotly.js-basic-dist");
  }
}

function usePlotly(callback: (Plotly: typeof import("plotly.js-basic-dist")) => void, deps: React.DependencyList) {
  useEffect(() => {
    import("plotly.js-basic-dist").then((m) => {
      const P = (m as unknown as { default: typeof import("plotly.js-basic-dist") }).default ?? m;
      callback(P as unknown as typeof import("plotly.js-basic-dist"));
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
}

const STRATUM_COLOR: Record<string, string> = {
  low: "#10B981", medium: "#F59E0B", high: "#EF4444",
};

function UncertaintyBands({ ensemble }: { ensemble: EnsembleSummary }) {
  const { percentiles: p } = ensemble;
  const metrics = [
    { key: "initial_served_pct" as const, label: "Initial Load Served", unit: "%", color: "#3B82F6", goodHigh: true },
    { key: "restoration_duration_h" as const, label: "Restoration Duration", unit: " h", color: "#F59E0B", goodHigh: false },
    { key: "ens_mwh" as const, label: "Energy Not Served", unit: " MWh", color: "#EF4444", goodHigh: false },
    { key: "maximum_loading_pct" as const, label: "Max Line Loading", unit: "%", color: "#8B5CF6", goodHigh: false },
  ];

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      {metrics.map(({ key, label, unit, color }) => {
        const vals = p[key];
        if (!vals) return null;
        const { p10, p50, p90 } = vals;
        const range = p90 - p10;
        const pad = range * 0.15 || Math.abs(p50) * 0.1 || 1;
        const lo = p10 - pad, hi = p90 + pad;
        const toX = (v: number) => Math.max(0, Math.min(100, ((v - lo) / (hi - lo)) * 100));
        const x10 = toX(p10), x50 = toX(p50), x90 = toX(p90);
        return (
          <div key={key}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", marginBottom: 4 }}>
              <span style={{ fontSize: 11, fontWeight: 700, color: "#374151" }}>{label}</span>
              <span style={{ fontSize: 11, color: "#6B7280", fontFamily: "monospace" }}>
                P10 {p10.toFixed(1)}{unit} · P50 {p50.toFixed(1)}{unit} · P90 {p90.toFixed(1)}{unit}
              </span>
            </div>
            <div style={{ position: "relative", height: 28, background: "#F3F4F6", borderRadius: 6 }}>
              {/* P10-P90 band */}
              <div style={{
                position: "absolute", top: "20%", height: "60%",
                left: `${x10}%`, width: `${x90 - x10}%`,
                background: `${color}33`, border: `1.5px solid ${color}66`, borderRadius: 4,
              }} />
              {/* P10 tick */}
              <div style={{ position: "absolute", top: "10%", height: "80%", left: `${x10}%`, width: 2, background: color, borderRadius: 1 }} />
              {/* P50 marker */}
              <div style={{
                position: "absolute", top: "50%", transform: "translate(-50%, -50%)",
                left: `${x50}%`, width: 10, height: 10, borderRadius: "50%",
                background: color, border: "2px solid white", boxShadow: `0 0 0 1px ${color}`,
              }} />
              {/* P90 tick */}
              <div style={{ position: "absolute", top: "10%", height: "80%", left: `${x90}%`, width: 2, background: color, borderRadius: 1 }} />
              {/* P50 label */}
              <div style={{
                position: "absolute", top: "50%", transform: "translateY(-50%)",
                left: `${x50 + 2}%`, fontSize: 9, fontWeight: 800, color, whiteSpace: "nowrap",
              }}>{p50.toFixed(1)}{unit}</div>
            </div>
          </div>
        );
      })}
    </div>
  );
}

function RunScatter({ ensemble }: { ensemble: EnsembleSummary }) {
  const ref = useRef<HTMLDivElement>(null);

  usePlotly((Plotly) => {
    if (!ref.current) return;
    const runs = ensemble.runs.filter((r) => r.converged && r.initial_served_pct != null);
    const strata = ["low", "medium", "high"];

    const traces = strata.map((stratum) => {
      const rows = runs.filter((r) => r.criticality_stratum === stratum);
      return {
        type: "scatter" as const,
        x: rows.map((r) => r.restoration_duration_h),
        y: rows.map((r) => r.initial_served_pct),
        mode: "markers" as const,
        name: stratum.charAt(0).toUpperCase() + stratum.slice(1) + " criticality",
        marker: { size: 8, color: STRATUM_COLOR[stratum], opacity: 0.85 },
        text: rows.map((r) => `L${r.proxy_line_ids.join("+L")}`),
        hovertemplate: "<b>%{text}</b><br>Duration: %{x:.2f}h<br>Initial served: %{y:.1f}%<extra>%{fullData.name}</extra>",
      };
    });

    const rep = runs.find((r) => r.mapping_index === ensemble.representative_mapping_index);
    if (rep) {
      (traces as unknown[]).push({
        type: "scatter",
        x: [rep.restoration_duration_h],
        y: [rep.initial_served_pct],
        mode: "markers",
        name: "Representative",
        marker: { size: 14, color: "#3B82F6", symbol: "star", line: { color: "#1D4ED8", width: 2 } },
        hovertemplate: "<b>Representative #" + rep.mapping_index + "</b><extra></extra>",
      });
    }

    (Plotly as unknown as { newPlot: (el: HTMLElement, data: unknown[], layout: unknown, config: unknown) => void }).newPlot(ref.current!, traces, {
      paper_bgcolor: "#FFFFFF", plot_bgcolor: "#F3F4F6",
      font: { color: "#111827", family: "Outfit, sans-serif", size: 11 },
      margin: { l: 50, r: 20, t: 10, b: 50 },
      xaxis: { title: "Restoration Duration (h)", gridcolor: "#E5E7EB", color: "#374151", titlefont: { size: 11 } },
      yaxis: { title: "Initial Load Served (%)", gridcolor: "#E5E7EB", color: "#374151", titlefont: { size: 11 } },
      legend: { font: { size: 11 }, bgcolor: "rgba(255,255,255,0.9)" },
      height: 280,
    }, { responsive: true, displayModeBar: false });
  }, [ensemble]);

  return <div ref={ref} />;
}

function StratumBoxPlot({ ensemble }: { ensemble: EnsembleSummary }) {
  const ref = useRef<HTMLDivElement>(null);

  usePlotly((Plotly) => {
    if (!ref.current) return;
    const runs = ensemble.runs.filter((r) => r.converged && r.restoration_duration_h != null);
    const strata = ["low", "medium", "high"];

    const traces = strata.map((stratum) => ({
      type: "box" as const,
      y: runs.filter((r) => r.criticality_stratum === stratum).map((r) => r.restoration_duration_h!),
      name: stratum.charAt(0).toUpperCase() + stratum.slice(1),
      marker: { color: STRATUM_COLOR[stratum] },
      fillcolor: `${STRATUM_COLOR[stratum]}33`,
      line: { color: STRATUM_COLOR[stratum] },
      boxmean: true,
    }));

    (Plotly as unknown as { newPlot: (el: HTMLElement, data: unknown[], layout: unknown, config: unknown) => void }).newPlot(ref.current!, traces, {
      paper_bgcolor: "#FFFFFF", plot_bgcolor: "#F3F4F6",
      font: { color: "#111827", family: "Outfit, sans-serif", size: 11 },
      margin: { l: 50, r: 20, t: 10, b: 50 },
      xaxis: { color: "#374151" },
      yaxis: { title: "Restoration Duration (h)", gridcolor: "#E5E7EB", color: "#374151", titlefont: { size: 11 } },
      showlegend: false,
      height: 240,
    }, { responsive: true, displayModeBar: false });
  }, [ensemble]);

  return <div ref={ref} />;
}

export default function EnsembleChart({ ensemble }: { ensemble: EnsembleSummary }) {
  const successful = ensemble.runs.filter((r) => r.converged).length;
  const { percentiles: p } = ensemble;

  return (
    <div>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(130px, 1fr))", gap: 10, marginBottom: 20 }}>
        {[
          { label: "Initial Load Served", vals: p.initial_served_pct, unit: "%" },
          { label: "Energy Not Served", vals: p.ens_mwh, unit: " MWh" },
          { label: "Restoration Time", vals: p.restoration_duration_h, unit: " h" },
          { label: "Max Line Loading", vals: p.maximum_loading_pct, unit: "%" },
        ].map(({ label, vals, unit }) =>
          vals ? (
            <div key={label} style={{ background: "var(--bg)", border: "1px solid var(--border)", borderRadius: 8, padding: "10px 12px" }}>
              <div style={{ fontSize: 10, color: "var(--text-faint)", textTransform: "uppercase", letterSpacing: "0.06em", marginBottom: 6 }}>{label}</div>
              {[["P10", vals.p10, "#6366F1"], ["P50", vals.p50, "#3B82F6"], ["P90", vals.p90, "#6366F1"]].map(([k, v, c]) => (
                <div key={String(k)} style={{ display: "flex", justifyContent: "space-between", fontSize: 12 }}>
                  <span style={{ color: String(c), fontWeight: 700, fontSize: 10 }}>{k}</span>
                  <span style={{ fontFamily: "monospace", color: "var(--text)" }}>{Number(v).toFixed(1)}{unit}</span>
                </div>
              ))}
            </div>
          ) : null
        )}
      </div>

      <div style={{ fontSize: 12, color: "var(--text-muted)", marginBottom: 12 }}>
        {successful}/{ensemble.runs.length} runs converged &middot; {ensemble.failed_runs} failed &middot;
        representative: #{ensemble.representative_mapping_index}
      </div>

      <div style={{ marginBottom: 16 }}>
        <div style={{ fontSize: 12, fontWeight: 600, color: "var(--text-muted)", textTransform: "uppercase", letterSpacing: "0.06em", marginBottom: 6 }}>
          Uncertainty Bands (P10-P50-P90)
        </div>
        <UncertaintyBands ensemble={ensemble} />
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16 }}>
        <div>
          <div style={{ fontSize: 12, fontWeight: 600, color: "var(--text-muted)", textTransform: "uppercase", letterSpacing: "0.06em", marginBottom: 6 }}>
            Duration vs Load Served
          </div>
          <div style={{ background: "#F3F4F6", borderRadius: 8, overflow: "hidden", border: "1px solid var(--border)" }}>
            <RunScatter ensemble={ensemble} />
          </div>
        </div>
        <div>
          <div style={{ fontSize: 12, fontWeight: 600, color: "var(--text-muted)", textTransform: "uppercase", letterSpacing: "0.06em", marginBottom: 6 }}>
            Duration Distribution by Stratum
          </div>
          <div style={{ background: "#F3F4F6", borderRadius: 8, overflow: "hidden", border: "1px solid var(--border)" }}>
            <StratumBoxPlot ensemble={ensemble} />
          </div>
        </div>
      </div>
    </div>
  );
}
