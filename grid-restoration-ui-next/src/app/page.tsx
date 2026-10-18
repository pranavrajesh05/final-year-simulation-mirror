import React from "react";
import { getEvents } from "@/lib/api";
import type { EventSummary } from "@/lib/api";
import EventCard from "./EventCard";

export const instant = false;

export default async function HomePage() {
  let events: EventSummary[] = [];
  let error: string | null = null;

  try {
    events = await getEvents();
  } catch (e) {
    error = e instanceof Error ? e.message : String(e);
  }

  const simReady = events.filter((e) => e.simulation_ready);
  const evidenceOnly = events.filter((e) => !e.simulation_ready);

  return (
    <div style={{ maxWidth: 1200, margin: "0 auto", padding: 0 }}>
      {/* Header bar */}
      <div style={{ background: "var(--primary)", color: "#FFFFFF", padding: "0 32px", height: 56, display: "flex", alignItems: "center", justifyContent: "space-between" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
          <div style={{ width: 28, height: 28, background: "rgba(255,255,255,0.15)", borderRadius: 6, display: "flex", alignItems: "center", justifyContent: "center" }}>
            <svg width="16" height="16" viewBox="0 0 16 16" fill="none">
              <path d="M8 2L10 6H14L11 9L12 13L8 11L4 13L5 9L2 6H6L8 2Z" fill="white" strokeWidth="0"/>
            </svg>
          </div>
          <div>
            <div style={{ fontWeight: 700, fontSize: 15, letterSpacing: "-0.01em" }}>Post-Disaster Grid Restoration</div>
            <div style={{ fontSize: 11, opacity: 0.75 }}>KSEB Kerala grid topology · NRSC/NDEM satellite evidence</div>
          </div>
        </div>
        <div style={{ fontSize: 11, opacity: 0.65 }}>AI-guided decision support</div>
      </div>

      <div style={{ padding: "28px 32px" }}>
        {/* Stats bar */}
        <div style={{ display: "flex", gap: 12, marginBottom: 24 }}>
          {[
            { label: "Total Events", value: events.length, color: "var(--text)" },
            { label: "Simulation Ready", value: simReady.length, color: "var(--success)" },
            { label: "Evidence Only", value: evidenceOnly.length, color: "var(--warn)" },
          ].map(({ label, value, color }) => (
            <div key={label} style={{ background: "#F3F4F6", border: "1px solid var(--border)", borderRadius: 8, padding: "10px 18px" }}>
              <div style={{ fontSize: 10, fontWeight: 600, color: "var(--text-faint)", textTransform: "uppercase", letterSpacing: "0.08em" }}>{label}</div>
              <div style={{ fontSize: 26, fontWeight: 800, color }}>{value}</div>
            </div>
          ))}
        </div>

        {error && (
          <div style={{ background: "#FEF2F2", border: "1px solid #FECACA", borderRadius: 8, padding: "12px 16px", color: "#DC2626", marginBottom: 20 }}>
            <strong>Backend unreachable:</strong> {error}
            <br /><span style={{ fontSize: 12, color: "#EF4444" }}>Start the FastAPI backend on port 8001.</span>
          </div>
        )}

        {/* Pipeline overview */}
        <div style={{ background: "#F3F4F6", border: "1px solid var(--border)", borderRadius: 8, padding: "14px 20px", marginBottom: 24 }}>
          <div style={{ fontSize: 11, fontWeight: 700, color: "var(--text-faint)", textTransform: "uppercase", letterSpacing: "0.08em", marginBottom: 12 }}>
            8-Step Processing Pipeline
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 0, overflowX: "auto", paddingBottom: 4 }}>
            {[
              "Satellite Obs.",
              "Asset Extract",
              "Intersection",
              "Damage Profile",
              "Criticality",
              "Proxy Pairs",
              "30x Ensemble",
              "P10/P50/P90",
            ].map((label, i, arr) => (
              <React.Fragment key={label}>
                <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 4, minWidth: 72 }}>
                  <div style={{
                    width: 28, height: 28, borderRadius: "50%",
                    background: "#DBEAFE", border: "1.5px solid #3B82F6",
                    display: "flex", alignItems: "center", justifyContent: "center",
                    fontSize: 11, fontWeight: 700, color: "#1D4ED8",
                  }}>{i + 1}</div>
                  <span style={{ fontSize: 9, fontWeight: 600, color: "var(--text-muted)", textAlign: "center", lineHeight: 1.2 }}>{label}</span>
                </div>
                {i < arr.length - 1 && (
                  <div style={{ width: 16, height: 1, background: "#D1D5DB", flexShrink: 0 }} />
                )}
              </React.Fragment>
            ))}
          </div>
        </div>

        {/* Events grid */}
        {events.length > 0 && (
          <>
            {simReady.length > 0 && (
              <div style={{ marginBottom: 24 }}>
                <div style={{ fontSize: 12, fontWeight: 700, color: "var(--text-faint)", textTransform: "uppercase", letterSpacing: "0.08em", marginBottom: 12 }}>
                  Simulation-Ready Events
                </div>
                <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(320px, 1fr))", gap: 12 }}>
                  {simReady.map((e) => <EventCard key={e.event_id} event={e} />)}
                </div>
              </div>
            )}
            {evidenceOnly.length > 0 && (
              <div>
                <div style={{ fontSize: 12, fontWeight: 700, color: "var(--text-faint)", textTransform: "uppercase", letterSpacing: "0.08em", marginBottom: 12 }}>
                  Evidence-Only Events
                  <span style={{ fontSize: 11, fontWeight: 400, marginLeft: 8, color: "var(--text-faint)" }}>
                    (click Extract Assets to enable simulation)
                  </span>
                </div>
                <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(320px, 1fr))", gap: 12 }}>
                  {evidenceOnly.map((e) => <EventCard key={e.event_id} event={e} />)}
                </div>
              </div>
            )}
          </>
        )}

        <footer style={{ marginTop: 40, paddingTop: 16, borderTop: "1px solid var(--border)", color: "var(--text-faint)", fontSize: 11 }}>
          KSEB Kerala grid topology (pse.kseb.in v3.2) · AC power flow simulation · flood exposure from NRSC official NDEM feeds
        </footer>
      </div>
    </div>
  );
}
