"use client";
import React from "react";

export type StepStatus = "idle" | "active" | "done" | "error";

export interface PipelineStepData {
  stepNum: number;
  title: string;
  subtitle?: string;
  status: StepStatus;
  stats?: { label: string; value: string | number; highlight?: boolean }[];
  badge?: string;
  badgeTone?: string;
}

export interface PipelineFlowProps {
  statuses: Record<number, StepStatus>;
  stepData?: Record<number, Partial<PipelineStepData>>;
  onStepClick?: (stepNum: number) => void;
}

const STEP_DEFS = [
  { stepNum: 1, title: "Satellite Observation", subtitle: "NRSC/NDEM flood polygons" },
  { stepNum: 2, title: "Asset Extraction", subtitle: "Overpass/OSM power infrastructure" },
  { stepNum: 3, title: "Geometric Intersection", subtitle: "Exact flood/asset overlap" },
  { stepNum: 4, title: "Damage Profile", subtitle: "Conservative / Expected / Severe" },
  { stepNum: 5, title: "Criticality Scoring", subtitle: "Loading, betweenness, N-1" },
  { stepNum: 6, title: "Proxy Pair Selection", subtitle: "Balanced by stratum (L/M/H)" },
  { stepNum: 7, title: "Ensemble Generation", subtitle: "30 AC-verified proxy runs" },
  { stepNum: 8, title: "P10 / P50 / P90", subtitle: "Uncertainty-aware results" },
];

const STATUS_STYLES: Record<StepStatus, { circle: string; border: string; text: string; label: string }> = {
  idle:   { circle: "#E5E7EB", border: "#E5E7EB", text: "#6B7280", label: "#6B7280" },
  active: { circle: "#3B82F6", border: "#3B82F6", text: "#1D4ED8", label: "#111827" },
  done:   { circle: "#10B981", border: "#10B981", text: "#065F46", label: "#111827" },
  error:  { circle: "#EF4444", border: "#EF4444", text: "#991B1B", label: "#111827" },
};

function StepCircle({ status, stepNum }: { status: StepStatus; stepNum: number }) {
  const s = STATUS_STYLES[status];
  const pulse = status === "active";
  return (
    <div style={{ position: "relative", display: "inline-flex", alignItems: "center", justifyContent: "center" }}>
      {pulse && (
        <div style={{
          position: "absolute", width: 36, height: 36, borderRadius: "50%",
          background: "#3B82F620", animation: "stepPulse 1.2s ease-in-out infinite",
        }} />
      )}
      <style>{`@keyframes stepPulse { 0%,100%{transform:scale(1);opacity:1} 50%{transform:scale(1.3);opacity:0.4} }`}</style>
      <div style={{
        width: 28, height: 28, borderRadius: "50%",
        background: status === "idle" ? "#FFFFFF" : s.circle,
        border: `2px solid ${s.border}`,
        display: "flex", alignItems: "center", justifyContent: "center",
        fontSize: 11, fontWeight: 700,
        color: status === "idle" ? "#9CA3AF" : "#FFFFFF",
        flexShrink: 0, position: "relative", zIndex: 1,
      }}>
        {status === "done" ? (
          <svg width="12" height="12" viewBox="0 0 12 12" fill="none">
            <path d="M2 6l3 3 5-5" stroke="#FFFFFF" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"/>
          </svg>
        ) : status === "error" ? (
          <span style={{ color: "#FFFFFF", fontSize: 13, fontWeight: 800 }}>!</span>
        ) : stepNum}
      </div>
    </div>
  );
}

function Arrow({ active }: { active: boolean }) {
  return (
    <svg width="20" height="16" viewBox="0 0 20 16" fill="none" style={{ flexShrink: 0 }}>
      <path d="M0 8H16M12 4L18 8L12 12" stroke={active ? "#3B82F6" : "#D1D5DB"} strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"/>
    </svg>
  );
}

function DownArrow() {
  return (
    <svg width="16" height="24" viewBox="0 0 16 24" fill="none" style={{ flexShrink: 0 }}>
      <path d="M8 0V20M4 16L8 22L12 16" stroke="#D1D5DB" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"/>
    </svg>
  );
}

function StepCard({ def, status, extraData, onClick }: {
  def: typeof STEP_DEFS[0];
  status: StepStatus;
  extraData?: Partial<PipelineStepData>;
  onClick?: () => void;
}) {
  const s = STATUS_STYLES[status];
  const stats = extraData?.stats ?? [];
  return (
    <div
      onClick={onClick}
      style={{
        width: 140, cursor: onClick ? "pointer" : "default",
        background: "#FFFFFF", border: `1.5px solid ${status === "idle" ? "#E5E7EB" : s.border}`,
        borderRadius: 8, padding: "10px 10px 8px",
        display: "flex", flexDirection: "column", gap: 6,
        transition: "border-color 0.2s",
      }}
    >
      <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
        <StepCircle status={status} stepNum={def.stepNum} />
        <div style={{ fontSize: 10, fontWeight: 700, color: s.label, lineHeight: 1.3 }}>
          {def.title}
        </div>
      </div>
      {stats.length > 0 && (
        <div style={{ display: "flex", flexDirection: "column", gap: 2 }}>
          {stats.map((st, i) => (
            <div key={i} style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <span style={{ fontSize: 9, color: "#9CA3AF" }}>{st.label}</span>
              <span style={{ fontSize: 10, fontWeight: 600, color: st.highlight ? s.text : "#374151", fontFamily: "monospace" }}>
                {st.value}
              </span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export default function PipelineFlow({ statuses, stepData = {}, onStepClick }: PipelineFlowProps) {
  const topRow = [1, 2, 3, 4];
  const botRow = [8, 7, 6, 5];

  return (
    <div style={{ background: "var(--surface)", borderRadius: 10, padding: "16px 20px", border: "1px solid var(--border)", overflowX: "auto" }}>
      {/* Top row: steps 1 → 4 */}
      <div style={{ display: "flex", alignItems: "center", gap: 4, marginBottom: 12 }}>
        {topRow.map((num, i) => {
          const def = STEP_DEFS[num - 1];
          const status = statuses[num] ?? "idle";
          const nextStatus = statuses[topRow[i + 1]] ?? "idle";
          const arrowActive = status === "done" && nextStatus !== "idle";
          return (
            <React.Fragment key={num}>
              <StepCard
                def={def}
                status={status}
                extraData={stepData[num]}
                onClick={onStepClick ? () => onStepClick(num) : undefined}
              />
              {i < topRow.length - 1 && <Arrow active={arrowActive} />}
            </React.Fragment>
          );
        })}
        {/* Down arrow at right side */}
        <div style={{ display: "flex", flexDirection: "column", alignItems: "center", marginLeft: 4 }}>
          <DownArrow />
        </div>
      </div>
      {/* Bottom row: steps 8 → 5 (reversed) */}
      <div style={{ display: "flex", alignItems: "center", gap: 4 }}>
        {botRow.map((num, i) => {
          const def = STEP_DEFS[num - 1];
          const status = statuses[num] ?? "idle";
          const nextNum = botRow[i + 1];
          const nextStatus = nextNum ? (statuses[nextNum] ?? "idle") : "idle";
          const arrowActive = status === "done" && nextStatus !== "idle";
          return (
            <React.Fragment key={num}>
              <StepCard
                def={def}
                status={status}
                extraData={stepData[num]}
                onClick={onStepClick ? () => onStepClick(num) : undefined}
              />
              {i < botRow.length - 1 && <Arrow active={arrowActive} />}
            </React.Fragment>
          );
        })}
      </div>
    </div>
  );
}
