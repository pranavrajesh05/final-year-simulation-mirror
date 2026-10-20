"use client";

import React, { useEffect, useMemo, useState, useRef } from "react";
import dynamic from "next/dynamic";
import Link from "next/link";
import type {
  EventDetail, EventSummary, MappingBatch, Mapping, EnsembleSummary,
  SimulationResult, NetworkInfo, RestoreStep,
} from "@/lib/api";
import { generateMappings, getEnsemble, runEnsemble, runCustomScenario, extractAssets, extractKsebAssets, sentinelImageUrl } from "@/lib/api";
import { Badge, Section, Loading, ErrorMsg } from "@/components/ui";
import type { StepStatus } from "@/components/PipelineFlow";
import type { EventMapProps } from "@/components/EventMap";
const PipelineFlow = dynamic(() => import("@/components/PipelineFlow"), { ssr: false });
const EnsembleChart = dynamic(() => import("@/components/EnsembleChart"), { ssr: false });
const RestorationChart = dynamic(() => import("@/components/RestorationChart"), { ssr: false });
const EventMap = dynamic(() => import("@/components/EventMap"), { ssr: false });
const ProxyNetworkMap = dynamic(() => import("@/components/ProxyNetworkMap"), { ssr: false });
const ImpedanceMatchPanel = dynamic(() => import("@/components/ImpedanceMatchPanel"), { ssr: false });

interface Props {
  eventId: string;
  event: EventDetail;
  summary: EventSummary | null;
  network: NetworkInfo | null;
}

const PROFILE_DESC: Record<string, string> = {
  conservative: "Single corridor out, others unchanged",
  expected: "Mirrored ensemble: A+B variants, first=out/derated",
  severe: "All corridors out simultaneously",
};

const PROFILE_COLOR: Record<string, string> = {
  conservative: "#10B981",
  expected: "#F59E0B",
  severe: "#EF4444",
};

const PROFILE_BADGE_TONE: Record<string, "success" | "warn" | "danger"> = {
  conservative: "success",
  expected: "warn",
  severe: "danger",
};

export default function EventDashboard({ eventId, event, summary, network }: Props) {
  const [profile, setProfile] = useState("expected");
  const [batch, setBatch] = useState<MappingBatch | null>(null);
  const [mappingIdx, setMappingIdx] = useState(0);
  const [ensemble, setEnsemble] = useState<EnsembleSummary | null>(null);
  const [simResult, setSimResult] = useState<SimulationResult | null>(null);
  const [recoveryIdx, setRecoveryIdx] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [observationIdx, setObservationIdx] = useState(0);
  const [sentinelCollection, setSentinelCollection] = useState("sentinel-1-grd");
  const [sentinelIdx, setSentinelIdx] = useState(0);
  const [selectedAsset, setSelectedAsset] = useState<string | null>(null);
  const [zoomAssetId, setZoomAssetId] = useState<string | null>(null);
  const [selectedCorridorId, setSelectedCorridorId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [busyLabel, setBusyLabel] = useState("Working...");
  const [extracting, setExtracting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const playRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const simReady = summary?.simulation_ready ?? false;
  const hasBundle = Boolean(event.exposure?.features?.length);
  const mapping: Mapping | null = batch?.mappings?.[mappingIdx] ?? null;
  const isRep = Boolean(mapping && ensemble?.representative_mapping_index === mapping.mapping_index);

  // Detected corridors from the exposure bundle — for the corridor selector
  const detectedCorridors = useMemo(() => {
    const groups: Record<string, { id: string; lines: { name: string; voltage: string; feeder_code: string }[] }> = {};
    for (const f of event.exposure?.features ?? []) {
      const p = f.properties ?? {};
      const gid = String(p.corridor_group_id ?? "");
      if (!gid) continue;
      if (!groups[gid]) groups[gid] = { id: gid, lines: [] };
      groups[gid].lines.push({ name: String(p.name ?? p.asset_id ?? ""), voltage: String(p.voltage_kv ?? ""), feeder_code: String(p.feeder_code ?? "") });
    }
    return Object.values(groups);
  }, [event.exposure]);

  const exposureInventory = useMemo(() => {
    const features = event.exposure?.features ?? [];
    // KSEB bundles use flood_exposed; OSM bundles use exact_flood_intersection
    const exact = features.filter((f) => f.properties?.exact_flood_intersection || f.properties?.flood_exposed);
    const count = (items: typeof features, roles: string[]) => items.filter((f) => roles.includes(String(f.properties?.asset_role ?? ""))).length;
    const nearest = (roles: string[]) => features
      .filter((f) => roles.includes(String(f.properties?.asset_role ?? "")) && !f.properties?.exact_flood_intersection && !f.properties?.flood_exposed)
      .sort((a, b) => (Number(a.properties?.distance_to_flood_m) ?? Infinity) - (Number(b.properties?.distance_to_flood_m) ?? Infinity))[0];
    return {
      exactTotal: exact.length,
      lines: count(exact, ["transmission_line"]),
      substations: count(exact, ["substation"]),
      transformers: count(exact, ["distribution_transformer", "power_transformer"]),
      nearestSubstation: nearest(["substation"]),
      nearestTransformer: nearest(["distribution_transformer", "power_transformer"]),
    };
  }, [event.exposure]);

  const recoveryStages: { label: string; time: number; snapshot: unknown; state: unknown }[] = useMemo(() => {
    if (!simResult) return [];
    const plan = simResult.plans?.hybrid_ml ?? Object.values(simResult.plans ?? {})[0];
    if (!plan) return [];
    const stages = [
      { label: "Damage state", time: 0, snapshot: simResult.damage?.snapshot, state: simResult.damage?.damaged_state },
      ...(plan.steps ?? []).map((step: RestoreStep) => ({
        label: step.action?.label ?? `Step ${step.step}`,
        time: step.t_end_h,
        snapshot: step.snapshot,
        state: step.state,
      })),
    ];
    // Propagate snapshot forward: injected substation steps have snapshot=null;
    // carry the previous snapshot so the network diagram stays up-to-date.
    for (let i = 1; i < stages.length; i++) {
      if (!stages[i].snapshot) stages[i] = { ...stages[i], snapshot: stages[i - 1].snapshot };
    }
    return stages;
  }, [simResult]);

  const activeRecovery = recoveryStages[recoveryIdx] ?? null;

  // KSEB assets (substations) already re-energised at the current playback step.
  // recoveryStages[0] is the damage state, so step N maps to plan.steps[N-1].
  const restoredAssetIds = useMemo(() => {
    if (!simResult) return [];
    const plan = simResult.plans?.hybrid_ml ?? Object.values(simResult.plans ?? {})[0];
    return (plan?.steps ?? [])
      .slice(0, recoveryIdx)
      .filter((st: RestoreStep) => st.action?.element_type === "substation_kseb")
      .map((st: RestoreStep) => String(st.action?.element_id ?? ""))
      .filter(Boolean);
  }, [simResult, recoveryIdx]);

  const proxyState = (proxyId: number) => {
    const snap = (activeRecovery?.snapshot as { lines?: { id: number; in_service: boolean }[] } | null)?.lines?.find((l) => l.id === proxyId);
    const damaged = simResult?.damage?.snapshot?.lines?.find((l) => l.id === proxyId);
    if (!snap) {
      const planned = mapping?.scenario?.contingencies?.find((c) => c.id === proxyId);
      return planned?.status === "out" ? "out" : planned?.status === "derated" ? "derated" : mapping ? "selected" : null;
    }
    if (!snap.in_service) return "out";
    return (damaged?.in_service === false) ? "restored" : "derated";
  };

  // Build a lookup of KSEB feeder metadata keyed by asset_id (present when topology_source = kseb_pse_v3.2)
  const ksebFeederMeta: Record<string, { name?: string; voltage_kv?: number; feeder_code?: string }> = {};
  if (batch?.kseb_source_feeders) {
    for (const f of batch.kseb_source_feeders as { asset_id: string; name?: string; voltage_kv?: number; feeder_code?: string }[]) {
      if (f.asset_id) ksebFeederMeta[f.asset_id] = f;
    }
  }

  const mappingLinks = mapping
    ? mapping.source_asset_ids.map((sourceId, i) => ({
        sourceId,
        proxyId: mapping.proxy_line_ids[i],
        order: i + 1,
        state: proxyState(mapping.proxy_line_ids[i]) as "out" | "derated" | "restored" | "selected" | null,
      }))
    : [];

  const stepStatuses = useMemo((): Record<number, StepStatus> => {
    const s: Record<number, StepStatus> = { 1: "idle", 2: "idle", 3: "idle", 4: "idle", 5: "idle", 6: "idle", 7: "idle", 8: "idle" };
    const flood = event.flood?.features?.length ?? 0;
    if (flood > 0) s[1] = "done";
    if (hasBundle) { s[2] = "done"; s[3] = "done"; }
    else if (s[1] === "done") s[2] = "active";
    if (batch) { s[4] = "done"; s[5] = "done"; s[6] = "done"; }
    else if (s[3] === "done") s[4] = "active";
    if (ensemble) { s[7] = "done"; }
    else if (batch) s[7] = "active";
    if (simResult) s[8] = "done";
    else if (ensemble) s[8] = "active";
    if (busy) {
      for (let i = 4; i <= 8; i++) { if (s[i] === "active") break; else if (s[i] !== "done") { s[i] = "active"; break; } }
    }
    return s;
  }, [event, hasBundle, batch, ensemble, simResult, busy]);

  const stepData = useMemo(() => ({
    1: { stats: [{ label: "Flood polygons", value: event.flood?.features?.length ?? 0, highlight: true }, { label: "Timeline steps", value: event.timeline?.length ?? 1 }] },
    2: { stats: [{ label: "OSM assets", value: event.exposure?.features?.length ?? (hasBundle ? "loaded" : "-") }, { label: "Eligible", value: exposureInventory.exactTotal, highlight: true }] },
    3: { stats: [{ label: "Exact overlaps", value: exposureInventory.exactTotal, highlight: exposureInventory.exactTotal > 0 }, { label: "Lines", value: exposureInventory.lines }, { label: "Substations", value: exposureInventory.substations }] },
    4: { stats: [{ label: "Profile", value: profile, highlight: true }, { label: "Mirrored", value: batch?.mirrored_assignment ? "Yes (A+B)" : "No" }] },
    5: { stats: [{ label: "Strata", value: "Low / Med / High" }] },
    6: { stats: [{ label: "Pairs generated", value: batch?.ensemble_size ?? 10 }, { label: "Seed", value: batch?.seed ?? 7 }] },
    7: { stats: ensemble ? [{ label: "Runs", value: `${ensemble.runs.filter((r) => r.converged).length}/${ensemble.runs.length}`, highlight: true }, { label: "Failed", value: ensemble.failed_runs }] : [] },
    8: { stats: ensemble?.percentiles?.restoration_duration_h ? [{ label: "P50 duration", value: `${ensemble.percentiles.restoration_duration_h.p50.toFixed(1)}h`, highlight: true }, { label: "P10-P90", value: `${ensemble.percentiles.restoration_duration_h.p10.toFixed(1)}-${ensemble.percentiles.restoration_duration_h.p90.toFixed(1)}h` }] : [] },
  }), [event, hasBundle, exposureInventory, profile, batch, ensemble]);

  useEffect(() => {
    if (playing && recoveryStages.length > 1) {
      playRef.current = setInterval(() => {
        setRecoveryIdx((i) => {
          if (i >= recoveryStages.length - 1) { setPlaying(false); return i; }
          return i + 1;
        });
      }, 900);
    } else {
      if (playRef.current) clearInterval(playRef.current);
    }
    return () => { if (playRef.current) clearInterval(playRef.current); };
  }, [playing, recoveryStages.length]);

  async function handleExtract() {
    setExtracting(true); setError(null);
    try {
      // Use real KSEB topology for Kerala events (all events shown are Kerala)
      const isKerala = summary?.region?.toLowerCase().includes("kerala") ?? true;
      if (isKerala) {
        await extractKsebAssets(eventId);
      } else {
        await extractAssets(eventId);
      }
      window.location.reload();
    }
    catch (e) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setExtracting(false); }
  }

  async function handleGenerate() {
    setBusy(true); setBusyLabel("Building scenario mappings..."); setError(null); setSimResult(null); setEnsemble(null); setRecoveryIdx(0);
    try {
      const corridorId = selectedCorridorId ?? undefined;
      const b = await generateMappings(profile, eventId, 10, 7, corridorId);
      setBatch(b);
      setBusyLabel("Running 10 AC-verified simulations… (~60 s)");
      try {
        const ens = await runEnsemble(profile, eventId, 10, 7, corridorId);
        setEnsemble(ens);
        const repIdx = b.mappings.findIndex((m) => m.mapping_index === ens.representative_mapping_index);
        setMappingIdx(Math.max(0, repIdx));
      } catch (e) {
        setError(`Ensemble run failed: ${e instanceof Error ? e.message : String(e)}`);
      }
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setBusy(false); setBusyLabel("Working..."); }
  }

  async function handleSimulate() {
    if (!mapping) return;
    setBusy(true); setError(null);
    try {
      const floodSubs = batch?.flood_exposed_substations ?? [];
      const r = await runCustomScenario(mapping.scenario, floodSubs);
      setSimResult(r); setRecoveryIdx(0); setPlaying(false);
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setBusy(false); }
  }

  function changeProfile(p: string) {
    setProfile(p); setBatch(null); setEnsemble(null); setSimResult(null);
    setMappingIdx(0); setRecoveryIdx(0); setPlaying(false); setSelectedCorridorId(null);
  }

  const sentinelRows = event.manifest?.sentinel?.[sentinelCollection] ?? [];
  const currentSentinelUrl = sentinelRows.length ? sentinelImageUrl(eventId, sentinelIdx, sentinelCollection) : undefined;

  // observationIdx 0 = union of every NRSC snapshot. Exposure flags in the bundle are
  // computed against that union, so a single snapshot can omit an exposed asset's water.
  const displayFlood = useMemo(() => {
    const timeline = event.timeline ?? [];
    if (observationIdx === 0 || timeline.length === 0) {
      const all = timeline.flatMap((t) => t.geojson?.features ?? []);
      if (all.length) return { type: "FeatureCollection" as const, features: all };
      return event.flood ?? { type: "FeatureCollection" as const, features: [] };
    }
    return timeline[observationIdx - 1]?.geojson ?? event.flood ?? { type: "FeatureCollection" as const, features: [] };
  }, [event, observationIdx]);

  const observationLabel = useMemo(() => {
    const timeline = event.timeline ?? [];
    if (observationIdx === 0) {
      const n = timeline.reduce((a, t) => a + (t.features ?? 0), 0) || (event.flood?.features?.length ?? 0);
      return `All observations \u00b7 ${n} polygons`;
    }
    const t = timeline[observationIdx - 1];
    return `${t?.timestamp?.slice(0, 10) ?? ""} \u00b7 ${t?.features ?? 0} polygons`;
  }, [event, observationIdx]);

  const bbox = summary?.bbox ?? event.manifest?.bbox ?? [76.25, 10.0, 76.39, 10.14];
  const canGenerate = hasBundle;

  return (
    <div style={{ minHeight: "100vh", background: "var(--bg)" }}>
      {/* Sticky header */}
      <div style={{ position: "sticky", top: 0, zIndex: 100, background: "#FFFFFF", borderBottom: "1.5px solid var(--border)", padding: "0 24px", height: 52, display: "flex", alignItems: "center", justifyContent: "space-between" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
          <Link href="/" style={{ color: "var(--text-faint)", textDecoration: "none", fontSize: 12, fontWeight: 500 }}>All Events</Link>
          <span style={{ color: "var(--border)" }}>/</span>
          <span style={{ color: "var(--text)", fontWeight: 700, fontSize: 14 }}>{summary?.name ?? eventId}</span>
          <Badge tone={simReady ? "success" : "warn"}>{simReady ? "Simulation Ready" : "Evidence Only"}</Badge>
          <Badge tone={PROFILE_BADGE_TONE[profile] ?? "muted"}>{profile}</Badge>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 16 }}>
          {ensemble && ensemble.percentiles.restoration_duration_h && (
            <div style={{ textAlign: "right" }}>
              <div style={{ fontSize: 9, fontWeight: 600, color: "var(--text-faint)", textTransform: "uppercase", letterSpacing: "0.06em" }}>P50 Duration</div>
              <div style={{ fontSize: 16, fontWeight: 800, color: "var(--text)", fontVariantNumeric: "tabular-nums" }}>{ensemble.percentiles.restoration_duration_h.p50.toFixed(1)}h</div>
            </div>
          )}
          {ensemble && ensemble.percentiles.initial_served_pct && (
            <div style={{ textAlign: "right" }}>
              <div style={{ fontSize: 9, fontWeight: 600, color: "var(--text-faint)", textTransform: "uppercase", letterSpacing: "0.06em" }}>Initial Served</div>
              <div style={{ fontSize: 16, fontWeight: 800, color: "var(--success)", fontVariantNumeric: "tabular-nums" }}>{ensemble.percentiles.initial_served_pct.p50.toFixed(0)}%</div>
            </div>
          )}
          <div style={{ display: "flex", gap: 4 }}>
            {["conservative", "expected", "severe"].map((p) => (
              <button key={p} onClick={() => changeProfile(p)} style={{ background: profile === p ? PROFILE_COLOR[p] : "#F3F4F6", color: profile === p ? "#FFFFFF" : "var(--text-faint)", border: "none", borderRadius: 5, padding: "4px 10px", fontSize: 11, fontWeight: 600, cursor: "pointer", textTransform: "capitalize" }}>{p}</button>
            ))}
          </div>
        </div>
      </div>

      <div style={{ maxWidth: 1400, margin: "0 auto", padding: "20px 24px" }}>
        <div style={{ marginBottom: 20 }}>
          <Section title="Processing pipeline">
            <PipelineFlow statuses={stepStatuses} stepData={stepData} />
          </Section>
        </div>

        {!hasBundle && !simReady && (
          <div style={{ background: "#FFFBEB", border: "1px solid #FDE68A", borderRadius: 8, padding: "14px 18px", marginBottom: 16, display: "flex", alignItems: "center", justifyContent: "space-between" }}>
            <div>
              <div style={{ fontWeight: 700, color: "#92400E" }}>No electrical asset data for this region</div>
            </div>
            <button onClick={handleExtract} disabled={extracting} style={{ background: "#F59E0B", border: "none", borderRadius: 6, color: "#FFFFFF", padding: "8px 16px", cursor: extracting ? "default" : "pointer", fontWeight: 700, fontSize: 13, whiteSpace: "nowrap", opacity: extracting ? 0.6 : 1 }}>
              {extracting ? "Extracting KSEB..." : "Extract KSEB Assets"}
            </button>
          </div>
        )}

        {/* Map + Network side by side */}
        <div style={{ display: "grid", gridTemplateColumns: "55% 45%", gap: 16, marginBottom: 20 }}>
          <Section title="Geographic evidence map">
            {(event.timeline?.length ?? 0) > 0 && (
              <div style={{ marginBottom: 10, display: "flex", alignItems: "center", gap: 12 }}>
                <span style={{ fontSize: 12, color: "var(--text-muted)", whiteSpace: "nowrap" }}>Observation</span>
                <input type="range" min={0} max={event.timeline?.length ?? 0} value={observationIdx}
                  onChange={(e) => setObservationIdx(Number(e.target.value))}
                  style={{ flex: 1, accentColor: "var(--primary)" }} />
                <span style={{ fontSize: 11, color: observationIdx === 0 ? "var(--primary)" : "var(--text-muted)", fontWeight: observationIdx === 0 ? 700 : 400, fontFamily: "monospace", whiteSpace: "nowrap" }}>
                  {observationLabel}
                </span>
              </div>
            )}
            {sentinelRows.length > 0 && (
              <div style={{ marginBottom: 10, display: "flex", alignItems: "center", gap: 10 }}>
                <select value={sentinelCollection} onChange={(e) => { setSentinelCollection(e.target.value); setSentinelIdx(0); }}
                  style={{ background: "#F3F4F6", border: "1px solid var(--border)", borderRadius: 4, color: "var(--text)", padding: "3px 8px", fontSize: 12 }}>
                  <option value="sentinel-1-grd">Sentinel-1 SAR</option>
                  <option value="sentinel-2-l2a">Sentinel-2 Optical</option>
                </select>
                <input type="range" min={0} max={sentinelRows.length - 1} value={sentinelIdx}
                  onChange={(e) => setSentinelIdx(Number(e.target.value))}
                  style={{ flex: 1, accentColor: "var(--primary)" }} />
                <span style={{ fontSize: 11, color: "var(--text-muted)", fontFamily: "monospace" }}>{sentinelRows[sentinelIdx]?.date}</span>
              </div>
            )}
            <div style={{ height: 340, borderRadius: 8, overflow: "hidden", border: "1px solid var(--border)" }}>
              <EventMap
                flood={displayFlood as EventMapProps["flood"]}
                exposure={event.exposure ?? { type: "FeatureCollection", features: [] }}
                bbox={bbox as [number, number, number, number]}
                sentinelUrl={currentSentinelUrl}
                selectedIds={mapping ? mapping.source_asset_ids : selectedAsset ? [selectedAsset] : []}
                mappingLinks={mappingLinks}
                onAssetClick={(id) => { setSelectedAsset(id); setZoomAssetId(id); }}
                zoomToAssetId={zoomAssetId}
              />
            </div>
            {/* Flood evidence panel */}
            <div style={{ marginTop: 12, background: "#F3F4F6", borderRadius: 8, padding: "10px 14px" }}>
              <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 8 }}>
                <span style={{ fontSize: 12, fontWeight: 700, color: "var(--text)", textTransform: "uppercase", letterSpacing: "0.06em" }}>Flood Intersection Result</span>
                <Badge tone={exposureInventory.exactTotal > 0 ? "warn" : "muted"}>{exposureInventory.exactTotal} exact overlaps</Badge>
              </div>
              <div style={{ display: "flex", gap: 20 }}>
                {[{ label: "Lines", value: exposureInventory.lines }, { label: "Substations", value: exposureInventory.substations }, { label: "Transformers", value: exposureInventory.transformers }].map(({ label, value }) => (
                  <div key={label}>
                    <span style={{ fontSize: 20, fontWeight: 800, color: value > 0 ? "#F59E0B" : "var(--text-faint)" }}>{value}</span>
                    <span style={{ fontSize: 11, color: "var(--text-muted)", marginLeft: 4 }}>{label}</span>
                  </div>
                ))}
              </div>
              {exposureInventory.nearestSubstation && (
                <div style={{ fontSize: 11, color: "var(--text-faint)", marginTop: 6 }}>
                  Nearest contextual substation: {Math.round(Number(exposureInventory.nearestSubstation.properties?.distance_to_flood_m))} m away (not flood-exposed)
                </div>
              )}
            </div>
          </Section>

          <Section title="Flood-exposed KSEB assets">
            {(() => {
              const features = event.exposure?.features ?? [];
              const isKseb = (event.exposure?.metadata as Record<string, unknown>)?.source === "kseb_pse_v3.2" || features.some((f) => String(f.properties?.source ?? "").startsWith("kseb"));
              if (!isKseb || features.length === 0) {
                return (
                  <div style={{ padding: "24px", textAlign: "center", color: "var(--text-faint)", fontSize: 13 }}>
                    <div style={{ fontSize: 32, marginBottom: 8 }}>🔌</div>
                    <div>No KSEB assets extracted.</div>
                  </div>
                );
              }
              const floodExposed = features.filter((f) => f.properties?.flood_exposed);
              const corridorGroups: Record<string, typeof features> = {};
              for (const f of features) {
                const gid = String(f.properties?.corridor_group_id ?? "");
                if (gid) (corridorGroups[gid] ??= []).push(f);
              }
              const substationRoles = new Set(["substation", "generating_station", "power_transformer"]);
              const floodSubstations = floodExposed.filter((f) => substationRoles.has(String(f.properties?.asset_role ?? "")));
              // Corridor members are already listed in the corridor box above — don't repeat them here.
              const floodLines = floodExposed.filter(
                (f) => !substationRoles.has(String(f.properties?.asset_role ?? "")) && !f.properties?.corridor_group_id,
              );
              const corridorLineCount = floodExposed.filter((f) => f.properties?.corridor_group_id).length;
              const voltageColor: Record<string, string> = {
                "400": "#DC2626", "320": "#EA580C", "220": "#D97706", "110": "#16A34A", "66": "#2563EB", "33": "#7C3AED",
              };
              return (
                <div>
                  {/* Corridor highlight */}
                  {Object.keys(corridorGroups).length > 0 && (
                    <div style={{ background: "#FEF3C7", border: "1.5px solid #F59E0B", borderRadius: 8, padding: "10px 14px", marginBottom: 12 }}>
                      <div style={{ fontSize: 10, fontWeight: 700, color: "#92400E", textTransform: "uppercase", letterSpacing: "0.08em", marginBottom: 6 }}>
                        ⚡ Simulatable corridors ({Object.keys(corridorGroups).length}) · {corridorLineCount} lines
                      </div>
                      {Object.entries(corridorGroups).map(([gid, members]) => (
                        <div key={gid} style={{ marginBottom: 6 }}>
                          <div style={{ fontSize: 10, color: "#78350F", fontFamily: "monospace", marginBottom: 4 }}>{gid}</div>
                          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                            {members.map((m) => (
                              <div key={String(m.properties?.asset_id)} onClick={() => setZoomAssetId(String(m.properties?.asset_id))}
                                style={{ background: "#FFFFFF", border: `2px solid ${voltageColor[String(m.properties?.voltage_kv ?? "")] ?? "#6B7280"}`, borderRadius: 6, padding: "5px 8px", cursor: "pointer" }}>
                                <div style={{ fontWeight: 700, fontSize: 12 }}>{String(m.properties?.name ?? m.properties?.asset_id)}</div>
                                <div style={{ fontSize: 10, color: "var(--text-faint)" }}>
                                  <span style={{ color: voltageColor[String(m.properties?.voltage_kv ?? "")] ?? "#6B7280", fontWeight: 700 }}>{String(m.properties?.voltage_kv)} kV</span>
                                  {" · "}{String(m.properties?.feeder_code ?? "")}
                                  {m.properties?.length_km ? ` · ${Number(m.properties.length_km).toFixed(1)} km` : ""}
                                </div>
                              </div>
                            ))}
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                  {/* ── Flood-exposed Substations — highlighted prominently ── */}
                  {floodSubstations.length > 0 && (
                    <div style={{ marginBottom: 12 }}>
                      <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 6 }}>
                        <span style={{ fontSize: 11, fontWeight: 700, color: "#DC2626", textTransform: "uppercase", letterSpacing: "0.06em" }}>⚠ Flood-exposed Substations ({floodSubstations.length})</span>
                        <span style={{ fontSize: 10, color: "var(--text-faint)" }}>— require inspection & re-energisation before restoration</span>
                      </div>
                      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(160px, 1fr))", gap: 6 }}>
                        {floodSubstations.map((f) => {
                          const vkv = String(f.properties?.voltage_kv ?? "");
                          const role = String(f.properties?.asset_role ?? "substation");
                          const color = voltageColor[vkv] ?? "#DC2626";
                          return (
                            <div key={String(f.properties?.asset_id)} onClick={() => setZoomAssetId(String(f.properties?.asset_id))}
                              style={{ background: "#FFF1F2", border: `1.5px solid ${color}55`, borderLeft: `4px solid ${color}`, borderRadius: 6, padding: "7px 10px", cursor: "pointer" }}>
                              <div style={{ display: "flex", alignItems: "center", gap: 5, marginBottom: 2 }}>
                                <div style={{ width: 7, height: 7, borderRadius: "50%", background: color, flexShrink: 0 }} />
                                <div style={{ fontWeight: 700, fontSize: 11, lineHeight: 1.2 }}>{String(f.properties?.name ?? f.properties?.asset_id)}</div>
                              </div>
                              <div style={{ fontSize: 10, color, fontWeight: 700, paddingLeft: 12 }}>{vkv} kV</div>
                              <div style={{ fontSize: 9, color: "var(--text-faint)", paddingLeft: 12 }}>{role.replace(/_/g, " ")}</div>
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  )}
                  {/* ── Flood-exposed Transmission Lines ── */}
                  {floodLines.length > 0 && (
                    <div style={{ marginBottom: 10 }}>
                      <div style={{ fontSize: 10, fontWeight: 700, color: "var(--text-faint)", textTransform: "uppercase", letterSpacing: "0.06em", marginBottom: 6 }}>
                        Flood-exposed, no parallel partner ({floodLines.length})
                      </div>
                      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(180px, 1fr))", gap: 5 }}>
                        {floodLines.map((f) => {
                          const vkv = String(f.properties?.voltage_kv ?? "");
                          const color = voltageColor[vkv] ?? "#9CA3AF";
                          return (
                            <div key={String(f.properties?.asset_id)} onClick={() => setZoomAssetId(String(f.properties?.asset_id))}
                              style={{ background: "#F9FAFB", border: "1px solid var(--border)", borderLeft: `3px solid ${color}`, borderRadius: 5, padding: "5px 8px", cursor: "pointer" }}>
                              <div style={{ fontWeight: 600, fontSize: 11, lineHeight: 1.2, marginBottom: 1 }}>{String(f.properties?.name ?? f.properties?.asset_id)}</div>
                              <div style={{ fontSize: 9, color: "var(--text-faint)" }}>
                                <span style={{ color, fontWeight: 700 }}>{vkv} kV</span>
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  )}
                  {/* Voltage legend */}
                  <div style={{ display: "flex", gap: 10, flexWrap: "wrap", marginTop: 4 }}>
                    {Object.entries(voltageColor).map(([kv, color]) => (
                      <div key={kv} style={{ display: "flex", alignItems: "center", gap: 3, fontSize: 10, color: "var(--text-muted)" }}>
                        <div style={{ width: 8, height: 8, borderRadius: "50%", background: color, flexShrink: 0 }} />
                        {kv} kV
                      </div>
                    ))}
                  </div>
                </div>
              );
            })()}
          </Section>
        </div>

        {/* Generate Mappings */}
        <Section title="Scenario ensemble">
          <div style={{ display: "grid", gridTemplateColumns: "auto 1fr", gap: 24, alignItems: "start" }}>
            <div style={{ minWidth: 260 }}>
              <div style={{ fontSize: 11, fontWeight: 700, color: "var(--text-faint)", textTransform: "uppercase", letterSpacing: "0.08em", marginBottom: 10 }}>Damage Profile</div>
              <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                {["conservative", "expected", "severe"].map((p) => (
                  <button key={p} onClick={() => changeProfile(p)} style={{ background: profile === p ? PROFILE_COLOR[p] : "#F3F4F6", border: `1.5px solid ${profile === p ? PROFILE_COLOR[p] : "var(--border)"}`, borderRadius: 8, padding: "10px 14px", cursor: "pointer", textAlign: "left", transition: "all 0.2s" }}>
                    <div style={{ fontWeight: 700, color: profile === p ? "#FFFFFF" : "var(--text)", fontSize: 13, textTransform: "capitalize" }}>{p}</div>
                    <div style={{ fontSize: 11, color: profile === p ? "rgba(255,255,255,0.8)" : "var(--text-muted)", marginTop: 2 }}>{PROFILE_DESC[p]}</div>
                  </button>
                ))}
              </div>
            </div>
            <div>
              {/* Corridor selector — pick which exposed corridor to simulate */}
              {detectedCorridors.length > 1 && (
                <div style={{ marginBottom: 14 }}>
                  <div style={{ fontSize: 11, fontWeight: 700, color: "var(--text-faint)", textTransform: "uppercase", letterSpacing: "0.06em", marginBottom: 8 }}>
                    Select corridor to simulate ({detectedCorridors.length} detected):
                  </div>
                  <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                    {detectedCorridors.map((c) => {
                      const defaultCorridor = detectedCorridors.reduce((best, cur) => Number(cur.lines[0]?.voltage ?? 0) > Number(best.lines[0]?.voltage ?? 0) ? cur : best, detectedCorridors[0]);
                      const isSelected = selectedCorridorId === c.id || (!selectedCorridorId && c === defaultCorridor);
                      const voltageColor: Record<string, string> = { "400": "#DC2626", "220": "#D97706", "110": "#16A34A", "66": "#2563EB", "33": "#7C3AED" };
                      const vkv = c.lines[0]?.voltage ?? "";
                      const color = voltageColor[vkv] ?? "#6B7280";
                      return (
                        <button key={c.id} onClick={() => setSelectedCorridorId(c.id)}
                          style={{ background: isSelected ? color : "#F3F4F6", border: `2px solid ${isSelected ? color : "var(--border)"}`, borderRadius: 8, padding: "8px 12px", cursor: "pointer", textAlign: "left" }}>
                          <div style={{ fontSize: 11, fontWeight: 700, color: isSelected ? "#FFFFFF" : "var(--text)" }}>
                            {c.lines.map((l) => l.name).join(" + ")}
                          </div>
                          <div style={{ fontSize: 10, color: isSelected ? "rgba(255,255,255,0.8)" : "var(--text-faint)" }}>
                            <span style={{ color: isSelected ? "#FFFFFF" : color, fontWeight: 700 }}>{vkv} kV</span>
                            {" · "}{c.lines[0]?.feeder_code}
                          </div>
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}
              <div style={{ display: "flex", gap: 10, marginBottom: 14, flexWrap: "wrap", alignItems: "center" }}>
                <button onClick={handleGenerate} disabled={busy || !canGenerate}
                  style={{ background: canGenerate ? "var(--primary)" : "#E5E7EB", border: "none", borderRadius: 6, color: canGenerate ? "#FFFFFF" : "var(--text-faint)", padding: "10px 22px", cursor: busy || !canGenerate ? "default" : "pointer", fontWeight: 700, fontSize: 14, opacity: busy ? 0.7 : 1 }}>
                  {busy ? busyLabel : "Generate Ensemble"}
                </button>
                <button onClick={handleSimulate} disabled={!mapping || busy}
                  style={{ background: mapping ? "#6366F1" : "#E5E7EB", border: "none", borderRadius: 6, color: mapping ? "#FFFFFF" : "var(--text-faint)", padding: "10px 22px", cursor: !mapping || busy ? "default" : "pointer", fontWeight: 700, fontSize: 14, opacity: busy ? 0.7 : 1 }}>
                  Run Simulation
                </button>
                {!canGenerate && !simReady && <span style={{ fontSize: 12, color: "var(--warn)", fontWeight: 600 }}>Extract assets first to generate mappings</span>}
                {busy && <Loading label="Processing..." />}
              </div>
              {error && <ErrorMsg msg={error} />}
              {batch && (
                <>
                  <div style={{ display: "flex", alignItems: "center", gap: 14, background: "#F3F4F6", borderRadius: 8, padding: "10px 14px", marginBottom: 12, flexWrap: "wrap" }}>
                    <div style={{ fontSize: 13, fontWeight: 700 }}>
                      {mapping?.source_asset_ids?.map((id) => ksebFeederMeta[id]?.name ?? id.split(".").pop()).join("  +  ")}
                    </div>
                    <span style={{ color: "var(--text-faint)", fontSize: 16 }}>&rarr;</span>
                    <div style={{ fontFamily: "monospace", fontSize: 14, fontWeight: 800 }}>
                      L{mapping?.proxy_line_ids.join(" + L")}
                    </div>
                    <div style={{ fontSize: 11, color: "var(--text-muted)", fontFamily: "monospace", marginLeft: "auto" }}>
                      {mapping?.scenario?.contingencies?.[0]?.damage_rule_id}
                    </div>
                    {isRep && <Badge tone="success">Representative</Badge>}
                    {mapping?.assignment_variant && <Badge tone="primary">Variant {mapping.assignment_variant}</Badge>}
                  </div>
                  {batch.proxy_selection && (
                    <ImpedanceMatchPanel
                      selection={batch.proxy_selection}
                      mapping={mapping}
                      feederNames={Object.fromEntries(
                        Object.entries(ksebFeederMeta).map(([k, v]) => [k, v.name ?? k])
                      )}
                    />
                  )}
                  <div style={{ display: "flex", gap: 10, marginBottom: 12, flexWrap: "wrap" }}>
                    {mappingLinks.map((link) => (
                      <div key={link.sourceId} style={{ background: "#FFFFFF", border: `1.5px solid ${link.state === "out" ? "#EF4444" : link.state === "restored" ? "#10B981" : link.state === "derated" ? "#F59E0B" : "var(--border)"}`, borderRadius: 8, padding: "10px 14px", minWidth: 180 }}>
                        <div style={{ fontSize: 10, fontWeight: 600, color: "var(--text-faint)", textTransform: "uppercase", letterSpacing: "0.06em", marginBottom: 4 }}>Corridor {link.order}</div>
                        <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                          <div>
                            <div style={{ fontSize: 10, color: "var(--text-faint)" }}>
                              {ksebFeederMeta[link.sourceId] ? "KSEB Feeder" : "Real Asset"}
                            </div>
                            {ksebFeederMeta[link.sourceId] ? (
                              <>
                                <div style={{ fontWeight: 700, fontSize: 12 }}>{ksebFeederMeta[link.sourceId].name}</div>
                                <div style={{ fontSize: 10, color: "var(--text-faint)", fontFamily: "monospace" }}>
                                  {ksebFeederMeta[link.sourceId].voltage_kv} kV · {ksebFeederMeta[link.sourceId].feeder_code}
                                </div>
                              </>
                            ) : (
                              <div style={{ fontFamily: "monospace", fontWeight: 700, fontSize: 12 }}>{String(link.sourceId).split(".").pop()}</div>
                            )}
                          </div>
                          <span style={{ color: "var(--primary)", fontWeight: 700 }}>&rarr;</span>
                          <div>
                            <div style={{ fontSize: 10, color: "var(--text-faint)" }}>AC Model Line</div>
                            <div style={{ fontFamily: "monospace", fontWeight: 700, fontSize: 12 }}>
                              {mapping?.proxy_descriptors?.[link.order - 1]?.name ?? `L${link.proxyId}`}
                            </div>
                            <div style={{ fontSize: 10, color: "var(--text-faint)" }}>
                              {mapping?.proxy_descriptors?.[link.order - 1]?.rating_mva} MVA · loading {mapping?.proxy_descriptors?.[link.order - 1]?.baseline_loading_pct?.toFixed(1)}%
                            </div>
                          </div>
                          {link.state && <Badge tone={link.state === "out" ? "danger" : link.state === "restored" ? "success" : "warn"}>{link.state}</Badge>}
                        </div>
                      </div>
                    ))}
                  </div>
                  <div style={{ marginTop: 4, display: "grid", gridTemplateColumns: "minmax(0, 1fr) 320px", gap: 16, alignItems: "start" }}>
                    <div>
                    <div style={{ fontSize: 11, color: "var(--text-faint)", fontWeight: 700, textTransform: "uppercase", letterSpacing: "0.06em", marginBottom: 8 }}>
                      Candidates ({batch.mappings.length})
                    </div>
                    <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(124px, 1fr))", gap: 6 }}>
                      {batch.mappings.map((m, i) => {
                        const isSelected = mappingIdx === i;
                        const isRepresentative = ensemble?.representative_mapping_index === m.mapping_index;
                        const stratumColor = m.criticality_stratum === "high" ? "#EF4444" : m.criticality_stratum === "medium" ? "#F59E0B" : "#10B981";
                        return (
                          <div key={m.mapping_index} onClick={() => { setMappingIdx(i); if (m.source_asset_ids[0]) setZoomAssetId(m.source_asset_ids[0]); }}
                            style={{ background: isSelected ? "#EFF6FF" : "#FFFFFF", border: `2px solid ${isSelected ? "#2563EB" : isRepresentative ? "#10B981" : "var(--border)"}`, borderRadius: 8, padding: "8px 10px", cursor: "pointer", position: "relative" }}>
                            {isRepresentative && (
                              <div style={{ position: "absolute", top: -7, right: 6, background: "#10B981", color: "#FFFFFF", fontSize: 8, fontWeight: 800, padding: "1px 5px", borderRadius: 3, textTransform: "uppercase", letterSpacing: "0.06em" }}>Rep</div>
                            )}
                            <div style={{ fontFamily: "monospace", fontWeight: 800, fontSize: 14, color: "var(--text)", letterSpacing: "-0.02em" }}>
                              L{m.proxy_line_ids.join(" + L")}
                            </div>
                            <div style={{ display: "flex", alignItems: "center", gap: 5, marginTop: 4 }}>
                              <div style={{ width: 7, height: 7, borderRadius: "50%", background: stratumColor, flexShrink: 0 }} />
                              <span style={{ fontSize: 9, fontWeight: 700, color: stratumColor, textTransform: "uppercase" }}>{m.criticality_stratum}</span>
                              {m.assignment_variant && <span style={{ fontSize: 9, color: "var(--text-faint)", marginLeft: "auto" }}>{m.assignment_variant}</span>}
                            </div>
                            {m.proxy_mean_x_pu != null && (
                              <div style={{ display: "flex", alignItems: "baseline", gap: 4, marginTop: 3, fontFamily: "monospace", fontSize: 9, color: "var(--text-faint)" }}>
                                <span>X {m.proxy_mean_x_pu.toFixed(4)}</span>
                                {m.x_pu_abs_error != null && <span style={{ marginLeft: "auto" }}>Δ {m.x_pu_abs_error.toFixed(4)}</span>}
                              </div>
                            )}
                          </div>
                        );
                      })}
                    </div>
                    </div>
                    <div>
                      <div style={{ fontSize: 11, color: "var(--text-faint)", fontWeight: 700, textTransform: "uppercase", letterSpacing: "0.06em", marginBottom: 8 }}>
                        AC model — L{mapping?.proxy_line_ids.join(" + L")}
                      </div>
                      <ProxyNetworkMap
                        splitLineId={mapping?.split_line_id ?? null}
                        proxyLineIds={mapping?.proxy_line_ids ?? []}
                        lineStates={Object.fromEntries((mapping?.scenario?.contingencies ?? []).map((c) => [c.id, c.status === "out" ? "out" : "derated"]))}
                        height={260}
                      />
                    </div>
                  </div>
                </>
              )}
            </div>
          </div>
        </Section>

        {ensemble && (
          <Section title="Ensemble results">
            <div>
              <EnsembleChart ensemble={ensemble} />
            </div>
          </Section>
        )}

        {simResult && (
          <Section title="Restoration playback">
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16, marginBottom: 16 }}>
              <div>
                <div style={{ fontSize: 11, fontWeight: 700, color: "var(--text-faint)", textTransform: "uppercase", letterSpacing: "0.06em", marginBottom: 8 }}>
                  KSEB geography{(batch?.flood_exposed_substations?.length ?? 0) > 0 ? ` · ${restoredAssetIds.length}/${batch?.flood_exposed_substations?.length} substations restored` : ""}
                </div>
                <div style={{ height: 320, borderRadius: 8, overflow: "hidden", border: "1px solid var(--border)" }}>
                  <EventMap
                    flood={displayFlood as EventMapProps["flood"]}
                    exposure={event.exposure ?? { type: "FeatureCollection", features: [] }}
                    bbox={bbox as [number, number, number, number]}
                    selectedIds={mapping?.source_asset_ids ?? []}
                    mappingLinks={mappingLinks}
                    zoomToAssetId={zoomAssetId}
                    restoredAssetIds={restoredAssetIds}
                  />
                </div>
              </div>
              <div>
                <div style={{ fontSize: 11, fontWeight: 700, color: "var(--text-faint)", textTransform: "uppercase", letterSpacing: "0.06em", marginBottom: 8 }}>
                  AC model — L{mapping?.proxy_line_ids.join(" + L") ?? "-"}
                </div>
                <ProxyNetworkMap
                  splitLineId={mapping?.split_line_id ?? null}
                  proxyLineIds={mapping?.proxy_line_ids ?? []}
                  lineStates={Object.fromEntries(mappingLinks.map((l) => [l.proxyId, l.state]))}
                  height={320}
                />
              </div>
              {(batch?.flood_exposed_substations?.length ?? 0) > 0 && (
                <div style={{ gridColumn: "1 / -1" }}>
                  <div style={{ fontSize: 11, fontWeight: 700, color: "var(--text-faint)", textTransform: "uppercase", letterSpacing: "0.06em", marginBottom: 8 }}>
                    Substations {restoredAssetIds.length}/{batch?.flood_exposed_substations?.length}
                  </div>
                  <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(150px, 1fr))", gap: 6 }}>
                    {(batch?.flood_exposed_substations ?? [])
                      .slice()
                      .sort((a, b) => (b.voltage_kv ?? 0) - (a.voltage_kv ?? 0))
                      .map((sub) => {
                        const done = restoredAssetIds.includes(sub.asset_id);
                        return (
                          <div key={sub.asset_id} onClick={() => setZoomAssetId(sub.asset_id)}
                            style={{ background: done ? "#F0FDF4" : "#FFF1F2", border: `1px solid ${done ? "#10B981" : "#FCA5A5"}`, borderLeft: `4px solid ${done ? "#10B981" : "#EF4444"}`, borderRadius: 6, padding: "6px 9px", cursor: "pointer" }}>
                            <div style={{ fontSize: 11, fontWeight: 700 }}>{sub.name}</div>
                            <div style={{ fontSize: 9, color: done ? "#047857" : "#B91C1C", fontWeight: 600 }}>
                              {sub.voltage_kv ?? "-"} kV · {done ? "restored" : "flooded"}
                            </div>
                          </div>
                        );
                      })}
                  </div>
                </div>
              )}
            </div>
            <div style={{ background: "#F3F4F6", borderRadius: 8, padding: "12px 16px", marginBottom: 16, border: "1px solid var(--border)" }}>
              <div style={{ display: "flex", alignItems: "center", gap: 12, marginBottom: 12 }}>
                <button onClick={() => setPlaying((v) => !v)} style={{ background: "var(--primary)", border: "none", borderRadius: 6, color: "#FFFFFF", padding: "6px 14px", cursor: "pointer", fontWeight: 700, fontSize: 13 }}>
                  {playing ? "Pause" : "Play"}
                </button>
                <button onClick={() => { setPlaying(false); setRecoveryIdx(0); }} style={{ background: "#FFFFFF", border: "1px solid var(--border)", borderRadius: 6, color: "var(--text-muted)", padding: "6px 14px", cursor: "pointer", fontSize: 13 }}>
                  Reset
                </button>
                <div style={{ flex: 1 }}>
                  <input type="range" min={0} max={recoveryStages.length - 1} value={recoveryIdx}
                    onChange={(e) => { setPlaying(false); setRecoveryIdx(Number(e.target.value)); }}
                    style={{ width: "100%", accentColor: "var(--primary)" }} />
                </div>
                <span style={{ fontSize: 12, color: "var(--text-muted)", fontFamily: "monospace", whiteSpace: "nowrap" }}>{(activeRecovery?.time as number)?.toFixed(2) ?? "0.00"}h</span>
              </div>
              <div style={{ fontWeight: 700, color: "var(--text)", fontSize: 14, marginBottom: 10 }}>{(activeRecovery?.label as string) ?? "-"}</div>
              <div style={{ display: "flex", gap: 20 }}>
                {[
                  { label: "Load served", value: `${((activeRecovery?.state as { load_served_pct?: number } | null)?.load_served_pct ?? 0).toFixed(1)}%`, color: "var(--success)" },
                  { label: "Vmin", value: `${((activeRecovery?.state as { vmin_pu?: number } | null)?.vmin_pu ?? 0).toFixed(3)} pu`, color: "var(--primary)" },
                  { label: "Max loading", value: `${((activeRecovery?.state as { max_line_loading_pct?: number } | null)?.max_line_loading_pct ?? 0).toFixed(1)}%`, color: "var(--warn)" },
                ].map(({ label, value, color }) => (
                  <div key={label}>
                    <div style={{ fontSize: 11, color: "var(--text-faint)", fontWeight: 600, textTransform: "uppercase", letterSpacing: "0.06em" }}>{label}</div>
                    <div style={{ fontSize: 20, fontWeight: 800, color, fontVariantNumeric: "tabular-nums" }}>{value}</div>
                  </div>
                ))}
              </div>
            </div>
            <RestorationChart result={simResult} currentTimeH={activeRecovery?.time as number | undefined} />

            {/* ── Electrician Priority Action List ─────────────────────── */}
            {(() => {
              const plan = simResult.plans?.hybrid_ml ?? Object.values(simResult.plans ?? {})[0];
              if (!plan?.steps?.length) return null;
              const KIND_ICON: Record<string, string> = {
                close_line: "⚡", reconnect_load: "🔌", restore_trafo: "🔧", reenergize_substation: "🏭", repair: "🛠", sync_islands: "🔗",
              };
              const KIND_COLOR: Record<string, string> = {
                close_line: "#2563EB", reconnect_load: "#16A34A", restore_trafo: "#9333EA", reenergize_substation: "#EA580C", repair: "#DC2626", sync_islands: "#0891B2",
              };
              return (
                <div style={{ marginTop: 20 }}>
                  <div style={{ fontSize: 13, fontWeight: 800, color: "var(--text)", textTransform: "uppercase", letterSpacing: "0.08em", marginBottom: 2 }}>
                    Field crew priority list
                  </div>
                  <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                    {plan.steps.map((step: RestoreStep, idx: number) => {
                      const kind = step.action?.kind ?? step.action?.type ?? "repair";
                      const color = KIND_COLOR[kind] ?? "#6B7280";
                      const icon = KIND_ICON[kind] ?? "🔧";
                      const deltaMw = step.delta?.served_mw ?? 0;
                      // Voltage/loading from this step's state vs previous step
                      const thisState = step.state as unknown as Record<string, number | null>;
                      const prevState = idx === 0
                        ? simResult.damage?.damaged_state as unknown as Record<string, number | null>
                        : plan.steps[idx - 1].state as unknown as Record<string, number | null>;
                      const vThis = thisState?.vmin_pu as number | null;
                      const vPrev = prevState?.vmin_pu as number | null;
                      const loadThis = thisState?.max_line_loading_pct as number | null;
                      const loadPrev = prevState?.max_line_loading_pct as number | null;
                      const deltaV = vThis != null && vPrev != null ? vThis - vPrev : null;
                      const deltaLoad = loadThis != null && loadPrev != null ? loadThis - loadPrev : null;
                      // recoveryStages[0] is the damage state, so plan step idx maps to stage idx+1
                      const isDone = recoveryIdx > idx;
                      const isCurrent = recoveryIdx === idx + 1;
                      return (
                        <div key={step.step} onClick={() => { setPlaying(false); setRecoveryIdx(idx + 1); }}
                          style={{ display: "flex", gap: 12, alignItems: "flex-start", cursor: "pointer",
                            background: isCurrent ? "#EFF6FF" : isDone ? "#F6FEF9" : "#FFFFFF",
                            border: `1.5px solid ${isCurrent ? "#2563EB" : isDone ? "#A7F3D0" : "var(--border)"}`,
                            borderRadius: 8, padding: "10px 14px",
                            opacity: isDone || isCurrent ? 1 : 0.55 }}>
                          <div style={{ minWidth: 28, height: 28, borderRadius: "50%", background: isDone ? "#10B981" : color, display: "flex", alignItems: "center", justifyContent: "center", color: "#FFFFFF", fontWeight: 800, fontSize: 13, flexShrink: 0 }}>
                            {isDone ? "\u2713" : idx + 1}
                          </div>
                          <div style={{ flex: 1 }}>
                            <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                              <span style={{ fontSize: 14, fontWeight: 700, color: "var(--text)" }}>{icon} {step.action?.label ?? `Step ${step.step}`}</span>
                              <span style={{ fontSize: 10, fontWeight: 700, color, textTransform: "uppercase", letterSpacing: "0.06em", background: `${color}18`, border: `1px solid ${color}40`, borderRadius: 4, padding: "1px 6px" }}>{kind.replace(/_/g, " ")}</span>
                              {step.action?.element_type && (
                                <span style={{ fontSize: 11, color: "var(--text-faint)", fontFamily: "monospace" }}>{step.action.element_type} #{step.action.element_id}</span>
                              )}
                            </div>
                            <div style={{ display: "flex", gap: 12, marginTop: 4, flexWrap: "wrap" }}>
                              {step.t_end_h != null && <span style={{ fontSize: 11, color: "var(--text-faint)" }}>⏱ by <strong>{step.t_end_h.toFixed(2)}h</strong></span>}
                              {step.action?.duration_h != null && <span style={{ fontSize: 11, color: "var(--text-faint)" }}>{step.action.duration_h.toFixed(1)}h work</span>}
                              {deltaMw > 0 && <span style={{ fontSize: 11, color: "#16A34A", fontWeight: 700 }}>+{deltaMw.toFixed(1)} MW</span>}
                              {step.delta?.energized_buses != null && step.delta.energized_buses > 0 && <span style={{ fontSize: 11, color: "#2563EB", fontWeight: 600 }}>+{step.delta.energized_buses} buses</span>}
                              {deltaV != null && <span style={{ fontSize: 11, color: deltaV >= 0 ? "#7C3AED" : "#EF4444", fontWeight: 600 }}>Vmin {deltaV >= 0 ? "+" : ""}{(deltaV * 1000).toFixed(1)} mpu</span>}
                              {deltaLoad != null && <span style={{ fontSize: 11, color: deltaLoad <= 0 ? "#16A34A" : "#F59E0B", fontWeight: 600 }}>Loading {deltaLoad >= 0 ? "+" : ""}{deltaLoad.toFixed(1)}%</span>}
                              {vThis != null && <span style={{ fontSize: 11, color: "var(--text-faint)" }}>→ Vmin {vThis.toFixed(4)} pu</span>}
                            </div>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                  {(plan.outstanding?.components?.length ?? 0) > 0 && (
                    <div style={{ marginTop: 12, background: "#FEF2F2", border: "1px solid #FCA5A5", borderRadius: 8, padding: "10px 14px" }}>
                      <div style={{ fontWeight: 700, color: "#DC2626", fontSize: 12, marginBottom: 4 }}>⛔ Outstanding — cannot restore automatically:</div>
                      {(plan.outstanding?.components ?? []).map((c: string) => <div key={c} style={{ fontSize: 11, color: "#7F1D1D", fontFamily: "monospace" }}>{c}</div>)}
                      {(plan.outstanding?.unrepairable ?? []).map((u: { key: string; name: string; note?: string }) => (
                        <div key={u.key} style={{ fontSize: 11, color: "#7F1D1D" }}>{u.name}{u.note ? ` — ${u.note}` : ""}</div>
                      ))}
                    </div>
                  )}
                </div>
              );
            })()}
          </Section>
        )}

        <footer style={{ marginTop: 32, paddingTop: 12, borderTop: "1px solid var(--border)", color: "var(--text-faint)", fontSize: 11 }}>
          {eventId} · KSEB PSE v3.2 · NRSC/NDEM
        </footer>
      </div>
    </div>
  );
}
