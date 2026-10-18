"use client";

import Link from "next/link";
import type { EventSummary } from "@/lib/api";

export default function EventCard({ event }: { event: EventSummary }) {
  const ready = event.simulation_ready;
  const hasBundle = event.has_exposure_bundle !== false;
  return (
    <Link href={`/events/${event.event_id}`} style={{ textDecoration: "none" }}>
      <div
        style={{
          background: "#FFFFFF",
          border: `1.5px solid ${ready ? "#10B981" : "#E5E7EB"}`,
          borderRadius: 8, padding: "16px 20px", cursor: "pointer",
          transition: "border-color 0.2s",
        }}
        onMouseEnter={(e) => { (e.currentTarget as HTMLElement).style.borderColor = "#3B82F6"; }}
        onMouseLeave={(e) => { (e.currentTarget as HTMLElement).style.borderColor = ready ? "#10B981" : "#E5E7EB"; }}
      >
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", marginBottom: 12 }}>
          <div>
            <div style={{ fontSize: 15, fontWeight: 700, color: "#111827", marginBottom: 2 }}>
              {event.name || event.event_id}
            </div>
            <div style={{ fontSize: 12, color: "#6B7280" }}>{event.region}</div>
          </div>
          <span style={{
            background: ready ? "#D1FAE5" : "#FEF3C7",
            color: ready ? "#065F46" : "#92400E",
            borderRadius: 4, padding: "2px 8px", fontSize: 11, fontWeight: 600,
            textTransform: "uppercase", letterSpacing: "0.06em", whiteSpace: "nowrap",
          }}>
            {ready ? "Simulation Ready" : "Evidence Only"}
          </span>
        </div>

        <div style={{ display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: 8, marginBottom: 12 }}>
          {[
            { label: "Assets", value: event.assets_total ?? 0 },
            { label: "Eligible", value: event.eligible_assets ?? 0 },
            { label: "Transformers", value: event.direct_transformer_count ?? 0 },
          ].map(({ label, value }) => (
            <div key={label} style={{ background: "#F3F4F6", borderRadius: 6, padding: "6px 10px" }}>
              <div style={{ fontSize: 10, color: "#6B7280", textTransform: "uppercase", letterSpacing: "0.06em", fontWeight: 600 }}>{label}</div>
              <div style={{ fontSize: 18, fontWeight: 700, color: "#111827" }}>{value}</div>
            </div>
          ))}
        </div>

        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
          {event.observation_dates && (
            <span style={{ fontSize: 11, color: "#6B7280", fontFamily: "monospace" }}>
              {event.observation_dates.start} to {event.observation_dates.end}
            </span>
          )}
          {!hasBundle && (
            <span style={{ fontSize: 11, color: "#92400E", background: "#FEF3C7", borderRadius: 3, padding: "1px 6px" }}>
              Extract assets to enable simulation
            </span>
          )}
        </div>
      </div>
    </Link>
  );
}
