"use client";

import React, { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { getCeaLineConstants } from "@/lib/api";
import type { CeaLineConstants } from "@/lib/api";

const MONO = "ui-monospace, SFMono-Regular, Menlo, monospace";

export default function CeaExhibitPage() {
  const [data, setData] = useState<CeaLineConstants | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [kv, setKv] = useState(400);
  const [km, setKm] = useState(90);

  useEffect(() => {
    getCeaLineConstants().then(setData).catch((e) => setErr(String(e)));
  }, []);

  const row = useMemo(() => data?.rows.find((r) => r.voltage_kv === kv) ?? null, [data, kv]);
  const x = row ? row.x_pu_per_km * km : null;
  const r = row ? row.r_pu_per_km * km : null;
  const inRange =
    x != null && data ? x >= data.ieee57_x_pu_range.min && x <= data.ieee57_x_pu_range.max : null;

  if (err) return <main style={{ padding: 32, fontFamily: MONO, color: "#B91C1C" }}>{err}</main>;
  if (!data) return <main style={{ padding: 32, color: "#94A3B8" }}>Loading</main>;

  return (
    <main style={{ maxWidth: 940, margin: "0 auto", padding: "32px 24px 64px", color: "var(--text)" }}>
      <Link href="/" style={{ fontSize: 12, color: "var(--primary)", textDecoration: "none" }}>&larr; Dashboard</Link>

      <h1 style={{ fontSize: 24, fontWeight: 800, margin: "14px 0 2px", letterSpacing: "-0.02em" }}>
        KSEB feeder impedance from CEA standard line constants
      </h1>
      <div style={{ fontSize: 12, color: "var(--text-muted)", marginBottom: 20 }}>{data.source}</div>

      <div style={{ display: "flex", gap: 28, flexWrap: "wrap", border: "1px solid var(--border)", borderRadius: 8, padding: "12px 16px", marginBottom: 22 }}>
        <Stat label="Base" value={`${data.base_mva} MVA`} />
        <Stat label="Formula" value={data.formula} mono />
        <Stat label="IEEE-57 lines" value={String(data.ieee57_x_pu_range.lines)} />
        <Stat label="IEEE-57 X range (pu)" value={`${data.ieee57_x_pu_range.min} – ${data.ieee57_x_pu_range.max}`} mono />
        <Stat label="IEEE-57 X median (pu)" value={String(data.ieee57_x_pu_range.median)} mono />
      </div>

      <H>Published constants — per unit / km / circuit at {data.base_mva} MVA</H>
      <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 12, marginBottom: 26 }}>
        <thead>
          <tr>
            {["kV", "Conductor", "Circuit", "R pu/km", "X pu/km", "B pu/km", "CEA row"].map((h) => (
              <Th key={h}>{h}</Th>
            ))}
          </tr>
        </thead>
        <tbody>
          {data.rows.map((rw) => (
            <tr key={rw.voltage_kv} style={{ background: rw.derived ? "#FFFBEB" : undefined }}>
              <Td bold mono>{rw.voltage_kv}</Td>
              <Td>{rw.conductor}</Td>
              <Td mono>{rw.circuit}</Td>
              <Td mono>{rw.r_pu_per_km.toExponential(4)}</Td>
              <Td mono bold>{rw.x_pu_per_km.toExponential(4)}</Td>
              <Td mono>{rw.b_pu_per_km.toExponential(4)}</Td>
              <Td>
                <span style={{ fontSize: 9, fontWeight: 700, padding: "2px 6px", borderRadius: 3, textTransform: "uppercase",
                  background: rw.derived ? "#FEF3C7" : "#D1FAE5", color: rw.derived ? "#92400E" : "#065F46" }}>
                  {rw.derived ? `rescaled from ${rw.derived_from_kv} kV` : "published"}
                </span>
              </Td>
            </tr>
          ))}
        </tbody>
      </table>
      <div style={{ fontSize: 11, color: "var(--text-muted)", marginTop: -18, marginBottom: 26 }}>
        {data.derivation_rule}
      </div>

      <H>Worked derivation</H>
      <div style={{ border: "1px solid var(--border)", borderRadius: 8, padding: "14px 16px", marginBottom: 26 }}>
        <div style={{ display: "flex", gap: 18, flexWrap: "wrap", alignItems: "flex-end", marginBottom: 14 }}>
          <label style={{ fontSize: 10, fontWeight: 700, color: "var(--text-faint)", textTransform: "uppercase", letterSpacing: "0.06em" }}>
            Voltage class
            <select value={kv} onChange={(e) => setKv(Number(e.target.value))}
              style={{ display: "block", marginTop: 4, fontFamily: MONO, fontSize: 14, padding: "6px 10px", borderRadius: 6, border: "1px solid var(--border)" }}>
              {data.rows.map((rw) => <option key={rw.voltage_kv} value={rw.voltage_kv}>{rw.voltage_kv} kV</option>)}
            </select>
          </label>
          <label style={{ fontSize: 10, fontWeight: 700, color: "var(--text-faint)", textTransform: "uppercase", letterSpacing: "0.06em" }}>
            Length km
            <input type="number" value={km} min={0} step={0.1} onChange={(e) => setKm(Number(e.target.value))}
              style={{ display: "block", marginTop: 4, fontFamily: MONO, fontSize: 14, padding: "6px 10px", width: 110, borderRadius: 6, border: "1px solid var(--border)" }} />
          </label>
        </div>
        <div style={{ fontFamily: MONO, fontSize: 13, lineHeight: 1.9 }}>
          <div style={{ color: "var(--text-muted)" }}>
            X_pu = {row?.x_pu_per_km.toExponential(4)} &times; {km}
          </div>
          <div style={{ fontSize: 20, fontWeight: 800 }}>
            X = {x != null ? x.toFixed(6) : "—"} pu
          </div>
          <div style={{ color: "var(--text-muted)" }}>R = {r != null ? r.toFixed(6) : "—"} pu</div>
          {inRange != null && (
            <div style={{ fontSize: 11, fontWeight: 700, color: inRange ? "#065F46" : "#92400E", marginTop: 4 }}>
              {inRange ? "within IEEE-57 X range" : "outside IEEE-57 X range"}
            </div>
          )}
        </div>
      </div>

      <H>Scope</H>
      <div style={{ fontSize: 12, color: "var(--text-muted)", lineHeight: 1.7, maxWidth: 760 }}>
        {data.limitation}
      </div>
    </main>
  );
}

function H({ children }: { children: React.ReactNode }) {
  return (
    <h2 style={{ fontSize: 11, fontWeight: 800, textTransform: "uppercase", letterSpacing: "0.08em", color: "var(--text-faint)", margin: "0 0 10px" }}>
      {children}
    </h2>
  );
}
function Stat({ label, value, mono }: { label: string; value: string; mono?: boolean }) {
  return (
    <div>
      <div style={{ fontSize: 9, fontWeight: 700, color: "var(--text-faint)", textTransform: "uppercase", letterSpacing: "0.06em" }}>{label}</div>
      <div style={{ fontSize: 13, fontWeight: 700, marginTop: 2, fontFamily: mono ? MONO : undefined }}>{value}</div>
    </div>
  );
}
function Th({ children }: { children: React.ReactNode }) {
  return (
    <th style={{ textAlign: "left", fontSize: 9, fontWeight: 700, textTransform: "uppercase", letterSpacing: "0.06em", color: "var(--text-faint)", padding: "6px 10px 6px 0", borderBottom: "1px solid var(--border)" }}>
      {children}
    </th>
  );
}
function Td({ children, mono, bold }: { children: React.ReactNode; mono?: boolean; bold?: boolean }) {
  return (
    <td style={{ padding: "7px 10px 7px 0", borderBottom: "1px solid #F1F5F9", fontFamily: mono ? MONO : undefined, fontWeight: bold ? 800 : undefined }}>
      {children}
    </td>
  );
}
