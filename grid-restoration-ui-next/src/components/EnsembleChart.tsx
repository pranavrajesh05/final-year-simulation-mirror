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
  const ref = useRef<HTMLDivElement>(null);

  usePlotly((Plotly) => {
    if (!ref.current) return;
    const { percentiles: p } = ensemble;
    const metrics = [
      { key: "initial_served_pct", label: "Initial Load Served (%)" },
      { key: "restoration_duration_h", label: "Restoration Duration (h)" },
      { key: "ens_mwh", label: "Energy Not Served (MWh)" },
      { key: "maximum_loading_pct", label: "Max Line Loading (%)" },
    ] as const;

    const traces = metrics.map((m) => {
      const vals = p[m.key];
      if (!vals) return null;
      return {
        type: "scatter" as const,
        x: [m.label, m.label, m.label],
        y: [vals.p10, vals.p50, vals.p90],
        mode: "markers+lines" as const,
        name: m.label,
        marker: { size: [10, 14, 10], color: ["#6366F1", "#3B82F6", "#6366F1"] },
        line: { color: "#D1D5DB", width: 2 },
        hovertemplate: "<b>%{y:.2f}</b><extra>%{meta}</extra>",
        meta: ["P10", "P50", "P90"],
        showlegend: false,
      };
    }).filter(Boolean);

    (Plotly as unknown as { newPlot: (el: HTMLElement, data: unknown[], layout: unknown, config: unknown) => void }).newPlot(ref.current!, traces, {
      paper_bgcolor: "#FFFFFF", plot_bgcolor: "#F3F4F6",
      font: { color: "#111827", family: "Outfit, sans-serif", size: 11 },
      margin: { l: 40, r: 20, t: 10, b: 80 },
      xaxis: { showgrid: false, tickfont: { size: 10 }, color: "#374151" },
      yaxis: { gridcolor: "#E5E7EB", color: "#374151" },
      height: 220,
    }, { responsive: true, displayModeBar: false });
  }, [ensemble]);

  return <div ref={ref} />;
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
