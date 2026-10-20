const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8001";

async function get<T>(path: string): Promise<T> {
  const res = await fetch(`${BASE}${path}`, { cache: "no-store" });
  if (!res.ok) throw new Error(`GET ${path} → ${res.status}`);
  return res.json();
}

async function post<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    cache: "no-store",
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`POST ${path} → ${res.status}: ${text.slice(0, 300)}`);
  }
  return res.json();
}

// ── Types ────────────────────────────────────────────────────────────────────

export interface EventSummary {
  event_id: string;
  name: string;
  region: string;
  bbox: [number, number, number, number];
  observation_dates: { start: string; end: string };
  assets_total: number;
  eligible_assets: number;
  direct_transformer_count: number;
  profiles: string[];
  simulation_ready: boolean;
  has_exposure_bundle?: boolean;
  regions: RegionDef[];
}

export interface RegionDef {
  id: string;
  name: string;
  bbox: [number, number, number, number];
  simulation_ready: boolean;
}

export interface EventDetail {
  exposure: GeoFeatureCollection;
  flood: GeoFeatureCollection;
  flood_overview: GeoFeatureCollection;
  timeline?: TimelineEntry[];
  manifest?: EventManifest;
}

export interface EventManifest {
  event_id: string;
  name: string;
  region: string;
  bbox: [number, number, number, number];
  start: string;
  end: string;
  simulation_ready: boolean;
  sentinel?: Record<string, SentinelEntry[]>;
  nrsc_snapshots?: NrscSnapshot[];
}

export interface NrscSnapshot {
  timestamp: string;
  path: string;
  features: number;
  source: string;
}

export interface SentinelEntry {
  date: string;
  path: string;
}

export interface TimelineEntry {
  timestamp: string;
  index: number;
  features: number;
  geojson: GeoFeatureCollection;
}

export interface GeoFeatureCollection {
  type: "FeatureCollection";
  metadata?: Record<string, unknown>;
  features: GeoFeature[];
}

export interface GeoFeature {
  type: "Feature";
  geometry: { type: string; coordinates: unknown };
  properties: Record<string, unknown>;
}

export interface KsebFeederMeta {
  asset_id: string;
  name?: string;
  voltage_kv?: number;
  feeder_code?: string;
  length_km?: number;
  owner?: string;
}

export interface FloodSubstation {
  asset_id: string;
  name: string;
  asset_role: string;
  voltage_kv?: number;
  feeder_code?: string;
}

export interface FeederImpedance {
  asset_id: string;
  voltage_kv?: number;
  length_km?: number;
  r_pu?: number;
  x_pu?: number;
  b_pu?: number;
  conductor?: string;
  circuit?: string;
  cea_derived?: boolean;
  source?: string;
}

export interface NetworkAugmentation {
  type: string;
  split_line: number;
  circuits: number[];
}

export interface ProxySelection {
  criterion: string;
  candidate_family?: string;
  augmentation?: {
    type: string;
    rule: string;
    equivalence: string;
    per_circuit_x_pu: string;
  } | null;
  target_x_pu: number | null;
  impedance_source: string;
  feeder_impedances: FeederImpedance[];
}

export interface MappingBatch {
  batch_id: string;
  event_id: string;
  profile: string;
  ensemble_size: number;
  seed: number;
  topology_source?: string;
  mirrored_assignment: boolean;
  mirrored_assignment_note?: string;
  claim: string;
  kseb_source_feeders?: KsebFeederMeta[];
  kseb_exposed_corridor?: Record<string, string>;
  flood_exposed_substations?: FloodSubstation[];
  proxy_selection?: ProxySelection;
  mappings: Mapping[];
}

export interface Mapping {
  mapping_index: number;
  criticality_stratum: "low" | "medium" | "high";
  pair_relation: string;
  split_line_id?: number | null;
  proxy_mean_x_pu?: number | null;
  x_pu_abs_error?: number | null;
  source_asset_ids: string[];
  proxy_line_ids: number[];
  proxy_descriptors: LineDescriptor[];
  assignment_variant?: "A" | "B" | null;
  scenario: Scenario;
}

export interface LineDescriptor {
  id: number;
  name: string;
  from_bus: number;
  to_bus: number;
  voltage_kv: number;
  rating_mva: number;
  baseline_loading_pct: number;
  criticality_score: number;
  criticality_stratum: string;
}

export interface Scenario {
  id: string;
  name: string;
  contingencies: Contingency[];
  network_augmentation?: NetworkAugmentation | null;
}

export interface Contingency {
  id: number;
  component_type: string;
  status: string;
  derate_pct?: number;
  source_asset_ids: string[];
  damage_rule_id: string;
  proxy_criticality_stratum: string;
  assignment_variant?: string;
}

export interface EnsembleSummary {
  batch_id: string;
  profile: string;
  representative_mapping_index: number;
  representative_scenario_id: string;
  failed_runs: number;
  percentiles: PercentileSet;
  runs: RunRow[];
}

export interface PercentileSet {
  initial_served_pct: Percentiles | null;
  final_served_pct: Percentiles | null;
  ens_mwh: Percentiles | null;
  restoration_duration_h: Percentiles | null;
  minimum_voltage_pu: Percentiles | null;
  maximum_loading_pct: Percentiles | null;
}

export interface Percentiles {
  p10: number;
  p50: number;
  p90: number;
}

export interface RunRow {
  mapping_index: number;
  criticality_stratum: string;
  proxy_line_ids: number[];
  converged: boolean;
  initial_served_pct: number | null;
  final_served_pct: number | null;
  ens_mwh: number | null;
  restoration_duration_h: number | null;
  minimum_voltage_pu: number | null;
  maximum_loading_pct: number | null;
  stop_reason: string;
}

export interface SimulationResult {
  scenario: Scenario;
  damage: {
    snapshot: NetworkSnapshot;
    damaged_state: GridState;
  };
  plans: Record<string, Plan>;
  comparison: { rows: Record<string, unknown>[] };
}

export interface Plan {
  initial_state: GridState;
  final_state: GridState & { total_load_mw?: number };
  curve: CurvePoint[];
  steps: RestoreStep[];
  stop_reason: string;
  outstanding?: {
    components: string[];
    shed_loads: string[];
    unrepairable: { key: string; name: string; note?: string }[];
  };
}

export interface RestoreStep {
  step: number;
  t_start_h?: number;
  t_end_h: number;
  action: {
    id: string;
    label: string;
    type?: string;
    kind?: string;
    element_type?: string;
    element_id?: number;
    key?: string;
    duration_h?: number;
  };
  snapshot: NetworkSnapshot;
  state: GridState;
  delta?: { served_mw?: number; energized_buses?: number };
  rationale?: string;
  rank?: number;
}

export interface NetworkSnapshot {
  buses: BusSnap[];
  lines: LineSnap[];
  trafos: TrafoSnap[];
}

export interface BusSnap {
  id: number;
  vm_pu: number | null;
  va_deg: number | null;
  in_service: boolean;
}

export interface LineSnap {
  id: number;
  from_bus?: number;
  to_bus?: number;
  in_service: boolean;
  loading_pct: number | null;
}

export interface TrafoSnap {
  id: number;
  from_bus?: number;
  to_bus?: number;
  in_service: boolean;
  loading_pct: number | null;
}

export interface GridState {
  load_served_pct: number | null;
  vmin_pu: number | null;
  vmax_pu: number | null;
  max_line_loading_pct: number | null;
  total_load_mw: number | null;
  converged: boolean | null;
}

export interface CurvePoint {
  t_h: number;
  served_mw: number;
  served_pct?: number;
  energized_buses?: number;
  critical_served_mw?: number;
}

export interface NetworkInfo {
  positions: Record<string, [number, number]>;
  snapshot: NetworkSnapshot;
  elements: {
    buses: unknown[];
    lines: unknown[];
    trafos: unknown[];
  };
}

// ── API calls ────────────────────────────────────────────────────────────────

export const getEvents = () => get<EventSummary[]>("/integration/events");
export const getEvent = (id: string) => get<EventDetail>(`/integration/events/${id}`);
export const getNetwork = () => get<NetworkInfo>("/network");

export const generateMappings = (
  profile: string,
  eventId?: string,
  ensembleSize = 30,
  seed = 7,
  corridorId?: string,
) =>
  post<MappingBatch>("/integration/map", {
    profile,
    event_id: eventId ?? null,
    ensemble_size: ensembleSize,
    seed,
    corridor_id: corridorId ?? null,
  });

export const getEnsemble = (batchId: string) =>
  get<EnsembleSummary>(`/integration/ensembles/${batchId}`);

export const runEnsemble = (
  profile: string,
  eventId?: string,
  ensembleSize = 30,
  seed = 7,
  corridorId?: string,
) =>
  post<EnsembleSummary>("/integration/ensembles/run", {
    profile,
    event_id: eventId ?? null,
    ensemble_size: ensembleSize,
    seed,
    policy: "hybrid_ml",
    corridor_id: corridorId ?? null,
  });

export const runCustomScenario = (scenario: Scenario, floodSubstations?: FloodSubstation[]) =>
  post<SimulationResult>("/scenarios/custom", { ...scenario, flood_substations: floodSubstations ?? [] });

export const extractAssets = (eventId: string) =>
  post<Record<string, unknown>>(`/integration/events/${eventId}/extract-assets`, {});

export const extractKsebAssets = (eventId: string) =>
  post<Record<string, unknown>>(`/integration/events/${eventId}/extract-kseb-assets`, {});

export const sentinelImageUrl = (eventId: string, index: number, collection: string) =>
  `${BASE}/integration/events/${eventId}/timeline/${index}/image?collection=${collection}`;

export interface CeaRow {
  voltage_kv: number;
  r_pu_per_km: number;
  x_pu_per_km: number;
  b_pu_per_km: number;
  conductor: string;
  circuit: string;
  derived: boolean;
  derived_from_kv: number | null;
}

export interface CeaLineConstants {
  base_mva: number;
  source: string;
  formula: string;
  derivation_rule: string;
  rows: CeaRow[];
  ieee57_x_pu_range: { lines: number; min: number; median: number; max: number };
  limitation: string;
}

export const getCeaLineConstants = () => get<CeaLineConstants>("/cea/line-constants");
