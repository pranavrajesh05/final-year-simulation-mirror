"use client";
import React from "react";

export function Badge({ children, tone = "default" }: { children: React.ReactNode; tone?: "success" | "warn" | "danger" | "default" | "primary" | "muted" }) {
  const colors: Record<string, { bg: string; color: string }> = {
    success: { bg: "#D1FAE5", color: "#065F46" },
    warn: { bg: "#FEF3C7", color: "#92400E" },
    danger: { bg: "#FEE2E2", color: "#991B1B" },
    primary: { bg: "#DBEAFE", color: "#1E40AF" },
    muted: { bg: "#F3F4F6", color: "#374151" },
    default: { bg: "#F3F4F6", color: "#374151" },
  };
  const c = colors[tone] ?? colors.default;
  return (
    <span style={{
      background: c.bg, color: c.color,
      borderRadius: 4, padding: "2px 8px",
      fontSize: 11, fontWeight: 600, textTransform: "uppercase",
      letterSpacing: "0.06em", whiteSpace: "nowrap",
    }}>{children}</span>
  );
}

export function Chip({ label, value }: { label: string; value: React.ReactNode; tone?: string }) {
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 2 }}>
      <div style={{ fontSize: 10, fontWeight: 600, color: "var(--text-faint)", textTransform: "uppercase", letterSpacing: "0.08em" }}>{label}</div>
      <div style={{ fontSize: 14, fontWeight: 600, color: "var(--text)" }}>{value}</div>
    </div>
  );
}

export function Section({ title, note, children, action }: { title: string; note?: string; children: React.ReactNode; action?: React.ReactNode }) {
  return (
    <section style={{ marginBottom: 24 }}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", marginBottom: 12, paddingBottom: 10, borderBottom: "2px solid var(--border)" }}>
        <div>
          <h2 style={{ fontSize: 13, fontWeight: 700, color: "var(--text)", textTransform: "uppercase", letterSpacing: "0.08em", margin: 0 }}>{title}</h2>
          {note && <p style={{ fontSize: 11, color: "var(--text-faint)", margin: "3px 0 0" }}>{note}</p>}
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}

export function Loading({ label = "Loading..." }: { label?: string }) {
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 8, padding: "12px 0", color: "var(--text-faint)", fontSize: 13 }}>
      <div style={{ width: 16, height: 16, border: "2px solid var(--border)", borderTopColor: "var(--primary)", borderRadius: "50%", animation: "spin 0.8s linear infinite" }} />
      <style>{`@keyframes spin { to { transform: rotate(360deg); } }`}</style>
      {label}
    </div>
  );
}

export function ErrorMsg({ msg }: { msg: string }) {
  return (
    <div style={{ background: "#FEF2F2", border: "1px solid #FECACA", borderRadius: 6, padding: "10px 14px", color: "#DC2626", fontSize: 13 }}>
      {msg}
    </div>
  );
}

export function AssumptionWarning({ children }: { children: React.ReactNode }) {
  return (
    <div style={{ background: "#FFFBEB", border: "1px solid #FDE68A", borderRadius: 6, padding: "10px 14px", color: "#92400E", fontSize: 12, marginTop: 10 }}>
      <strong>Assumption: </strong>{children}
    </div>
  );
}

export function ClaimBox({ children }: { children: React.ReactNode }) {
  return (
    <div style={{ background: "#EFF6FF", border: "1px solid #BFDBFE", borderRadius: 6, padding: "10px 14px", color: "#1E40AF", fontSize: 12 }}>
      {children}
    </div>
  );
}

export function Stat({ label, value, color }: { label: string; value: string | number; color?: string }) {
  return (
    <div style={{ background: "var(--bg)", border: "1px solid var(--border)", borderRadius: 6, padding: "10px 14px" }}>
      <div style={{ fontSize: 10, fontWeight: 600, color: "var(--text-faint)", textTransform: "uppercase", letterSpacing: "0.08em", marginBottom: 4 }}>{label}</div>
      <div style={{ fontSize: 22, fontWeight: 700, color: color ?? "var(--text)", fontVariantNumeric: "tabular-nums" }}>{value}</div>
    </div>
  );
}

export function KpiRow({ stats }: { stats: { label: string; value: string | number; color?: string }[] }) {
  return (
    <div style={{ display: "grid", gridTemplateColumns: `repeat(${stats.length}, 1fr)`, gap: 8 }}>
      {stats.map((s) => <Stat key={s.label} {...s} />)}
    </div>
  );
}
