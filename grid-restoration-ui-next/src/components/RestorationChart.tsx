"use client";

import React, { useEffect, useRef } from "react";
import {
  Chart as ChartJS, CategoryScale, LinearScale, PointElement, LineElement,
  LineController, Title, Tooltip, Legend, type ChartOptions,
} from "chart.js";
import annotationPlugin from "chartjs-plugin-annotation";
import type { SimulationResult } from "@/lib/api";

ChartJS.register(CategoryScale, LinearScale, PointElement, LineElement, LineController, Title, Tooltip, Legend);
try { ChartJS.register(annotationPlugin); } catch {}

interface RestorationChartProps {
  result: SimulationResult;
  currentTimeH?: number;
}

export default function RestorationChart({ result, currentTimeH }: RestorationChartProps) {
  const loadRef = useRef<HTMLCanvasElement>(null);
  const voltRef = useRef<HTMLCanvasElement>(null);
  const loadChart = useRef<ChartJS | null>(null);
  const voltChart = useRef<ChartJS | null>(null);

  useEffect(() => {
    // Pick the primary policy plan
    const [primaryPolicy, plan] = Object.entries(result.plans ?? {})[0] ?? [];
    if (!plan) return;

    const points = plan.curve ?? [];
    const totalMw = (plan.final_state as unknown as Record<string, number>)?.total_load_mw ?? 1250.8;
    const damagePct = (result.damage?.damaged_state as unknown as Record<string, number>)?.load_served_pct ?? null;
    const damageVmin = (result.damage?.damaged_state as unknown as Record<string, number>)?.vmin_pu ?? null;
    const damageMaxLoad = (result.damage?.damaged_state as unknown as Record<string, number>)?.max_line_loading_pct ?? null;

    // Build curve data: prepend t=0 damage point so chart shows fault→recovery
    interface CurvePt { t_h: number; served_mw?: number; served_pct?: number }
    const pct0 = damagePct ?? (points[0] ? ((points[0] as CurvePt).served_pct ?? ((points[0] as CurvePt).served_mw ?? 0) / totalMw * 100) : 0);

    const loadData = [
      { x: 0, y: Number(pct0.toFixed(2)) },
      ...points.map((p) => {
        const pp = p as unknown as Record<string, number>;
        return {
          x: pp.t_h,
          y: pp.served_pct != null ? Number(pp.served_pct.toFixed(2)) : Number((pp.served_mw / totalMw * 100).toFixed(2)),
        };
      }),
    ];

    // Build per-step voltage and loading series from step states
    const steps = plan.steps ?? [];
    const voltData: { x: number; y: number }[] = [];
    const loadingData: { x: number; y: number }[] = [];
    if (damageVmin != null) voltData.push({ x: 0, y: Number(damageVmin.toFixed(4)) });
    if (damageMaxLoad != null) loadingData.push({ x: 0, y: Number(damageMaxLoad.toFixed(1)) });
    for (const step of steps) {
      const s = step.state as unknown as Record<string, number | null>;
      if (s?.vmin_pu != null) voltData.push({ x: step.t_end_h, y: Number((s.vmin_pu as number).toFixed(4)) });
      if (s?.max_line_loading_pct != null) loadingData.push({ x: step.t_end_h, y: Number((s.max_line_loading_pct as number).toFixed(1)) });
    }

    const annotations: Record<string, object> = {};
    if (currentTimeH !== undefined) {
      annotations.playhead = {
        type: "line", xMin: currentTimeH, xMax: currentTimeH,
        borderColor: "#6B7280", borderWidth: 1.5, borderDash: [4, 4],
      };
    }

    const commonOpts = (yLabel: string, yMin?: number, yMax?: number): ChartOptions<"line"> => ({
      responsive: true, maintainAspectRatio: false,
      animation: { duration: 200 },
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: { labels: { color: "#374151", font: { size: 11 }, boxWidth: 12 } },
        tooltip: { backgroundColor: "#FFFFFF", borderColor: "#E5E7EB", borderWidth: 1, titleColor: "#111827", bodyColor: "#374151" },
        ...(Object.keys(annotations).length
          ? { annotation: { annotations } }
          : {}),
      },
      scales: {
        x: {
          type: "linear",
          title: { display: true, text: "Time (hours)", color: "#374151", font: { size: 10 } },
          ticks: { color: "#374151", font: { size: 10 } },
          grid: { color: "#E5E7EB" },
        },
        y: {
          min: yMin, max: yMax,
          title: { display: true, text: yLabel, color: "#374151", font: { size: 10 } },
          ticks: { color: "#374151", font: { size: 10 } },
          grid: { color: "#E5E7EB" },
        },
      },
    });

    // --- Load served chart ---
    if (loadRef.current) {
      const ctx = loadRef.current.getContext("2d");
      if (ctx) {
        loadChart.current?.destroy();
        const allY = loadData.map((p) => p.y);
        const minY = Math.max(0, Math.min(...allY) - 5);
        // Only show "flat 100%" warning if it IS flat at 100%
        const isFlat = allY.every((v) => v >= 99.5);
        loadChart.current = new ChartJS(ctx, {
          type: "line",
          data: {
            datasets: [
              {
                label: `${primaryPolicy?.replace(/_/g, " ") ?? "policy"} — load served`,
                data: isFlat ? [] : loadData,
                borderColor: "#3B82F6", backgroundColor: "#3B82F622",
                borderWidth: 2, pointRadius: 3, tension: 0.2, fill: true,
              },
            ],
          },
          options: commonOpts("Load Served (%)", isFlat ? 0 : minY, 105),
        });
        // If flat, draw a note directly on canvas
        if (isFlat && ctx) {
          // drawn after chart init — show text note
          setTimeout(() => {
            if (!loadRef.current) return;
            const c = loadRef.current.getContext("2d");
            if (!c) return;
            c.font = "12px sans-serif";
            c.fillStyle = "#6B7280";
            c.textAlign = "center";
            c.fillText("Load served: 100% throughout — IEEE-57 proxy lines not critical to load shedding.", loadRef.current.width / 2, loadRef.current.height / 2 - 10);
            c.fillText("Voltage & thermal metrics below show real impact.", loadRef.current.width / 2, loadRef.current.height / 2 + 10);
          }, 300);
        }
      }
    }

    // --- Voltage + Loading chart ---
    if (voltRef.current) {
      const ctx = voltRef.current.getContext("2d");
      if (ctx) {
        voltChart.current?.destroy();
        voltChart.current = new ChartJS(ctx, {
          type: "line",
          data: {
            datasets: [
              {
                label: "Vmin (pu)",
                data: voltData,
                borderColor: "#7C3AED", backgroundColor: "transparent",
                borderWidth: 2, pointRadius: 4, tension: 0.2, yAxisID: "yVolt",
              },
              {
                label: "Max line loading (%)",
                data: loadingData,
                borderColor: "#EF4444", backgroundColor: "transparent",
                borderWidth: 2, pointRadius: 4, tension: 0.2, yAxisID: "yLoad",
                borderDash: [4, 3],
              },
            ],
          },
          options: {
            responsive: true, maintainAspectRatio: false,
            animation: { duration: 200 },
            interaction: { mode: "index", intersect: false },
            plugins: {
              legend: { labels: { color: "#374151", font: { size: 11 }, boxWidth: 12 } },
              tooltip: { backgroundColor: "#FFFFFF", borderColor: "#E5E7EB", borderWidth: 1, titleColor: "#111827", bodyColor: "#374151" },
              ...(Object.keys(annotations).length ? { annotation: { annotations } } : {}),
            },
            scales: {
              x: {
                type: "linear",
                title: { display: true, text: "Time (hours)", color: "#374151", font: { size: 10 } },
                ticks: { color: "#374151", font: { size: 10 } },
                grid: { color: "#E5E7EB" },
              },
              yVolt: {
                position: "left" as const,
                title: { display: true, text: "Vmin (pu)", color: "#7C3AED", font: { size: 10 } },
                ticks: { color: "#7C3AED", font: { size: 10 } },
                grid: { color: "#E5E7EB" },
              },
              yLoad: {
                position: "right" as const,
                title: { display: true, text: "Max loading (%)", color: "#EF4444", font: { size: 10 } },
                ticks: { color: "#EF4444", font: { size: 10 } },
                grid: { drawOnChartArea: false },
              },
            },
          },
        });
      }
    }

    return () => {
      loadChart.current?.destroy(); loadChart.current = null;
      voltChart.current?.destroy(); voltChart.current = null;
    };
  }, [result, currentTimeH]);

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      <div>
        <div style={{ fontSize: 10, fontWeight: 700, color: "#9CA3AF", textTransform: "uppercase", letterSpacing: "0.06em", marginBottom: 4 }}>Load Served (%)</div>
        <div style={{ height: 160, position: "relative", background: "#FFFFFF", borderRadius: 8, border: "1px solid #E5E7EB", padding: "6px" }}>
          <canvas ref={loadRef} />
        </div>
      </div>
      <div>
        <div style={{ fontSize: 10, fontWeight: 700, color: "#9CA3AF", textTransform: "uppercase", letterSpacing: "0.06em", marginBottom: 4 }}>Voltage profile & Thermal loading — per restoration step</div>
        <div style={{ height: 180, position: "relative", background: "#FFFFFF", borderRadius: 8, border: "1px solid #E5E7EB", padding: "6px" }}>
          <canvas ref={voltRef} />
        </div>
      </div>
    </div>
  );
}
