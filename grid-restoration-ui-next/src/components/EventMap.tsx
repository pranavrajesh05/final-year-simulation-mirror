"use client";

import React, { useEffect, useRef } from "react";
import type { GeoFeatureCollection } from "@/lib/api";

export interface EventMapProps {
  flood: GeoFeatureCollection;
  exposure: GeoFeatureCollection;
  bbox: [number, number, number, number];
  sentinelUrl?: string;
  selectedIds?: string[];
  mappingLinks?: MappingLink[];
  onAssetClick?: (assetId: string) => void;
  zoomToAssetId?: string | null;
  restoredAssetIds?: string[];
}

export interface MappingLink {
  sourceId: string;
  proxyId: number;
  order: number;
  state: "out" | "derated" | "restored" | "selected" | null;
}

const STATE_COLOR: Record<string, string> = {
  out: "#EF4444", derated: "#F59E0B", restored: "#10B981", selected: "#3B82F6",
};

export default function EventMap({
  flood, exposure, bbox, sentinelUrl, selectedIds = [], mappingLinks = [], onAssetClick, zoomToAssetId,
  restoredAssetIds = [],
}: EventMapProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<unknown>(null);
  const layersRef = useRef<{ flood?: unknown; exposure?: unknown; sentinel?: unknown }>({});
  const featureLayerMap = useRef<Map<string, unknown>>(new Map());

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;
    let cancelled = false;

    import("leaflet").then((leaflet) => {
      if (cancelled || !containerRef.current || mapRef.current) return;
      const L = leaflet.default ?? (leaflet as unknown as typeof import("leaflet"));
      import("leaflet/dist/leaflet.css").catch(() => {});

      const [west, south, east, north] = bbox;
      const map = L.map(containerRef.current, { zoomControl: true, preferCanvas: true });
      mapRef.current = map;
      map.fitBounds([[south, west], [north, east]], { padding: [20, 20] });
      L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
        maxZoom: 19,
      }).addTo(map);
      rebuildLayers(L);
    });

    return () => {
      cancelled = true;
      if (mapRef.current) {
        (mapRef.current as ReturnType<typeof import("leaflet").map>).remove();
        mapRef.current = null;
        layersRef.current = {};
      }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function rebuildLayers(L: typeof import("leaflet")) {
    const map = mapRef.current as ReturnType<typeof L.map> | null;
    if (!map) return;
    const layers = layersRef.current;

    if (layers.flood) { (layers.flood as ReturnType<typeof L.geoJSON>).remove(); }
    if (layers.exposure) { (layers.exposure as ReturnType<typeof L.geoJSON>).remove(); }
    if (layers.sentinel) { (layers.sentinel as ReturnType<typeof L.imageOverlay>).remove(); }

    layers.flood = L.geoJSON(flood as Parameters<typeof L.geoJSON>[0], {
      style: { color: "#22D3EE", weight: 1.5, fillColor: "#22D3EE", fillOpacity: 0.25, opacity: 0.9 },
    }).addTo(map);

    const linkMap = Object.fromEntries(mappingLinks.map((l) => [l.sourceId, l]));
    const selectedSet = new Set(selectedIds);
    const restoredSet = new Set(restoredAssetIds);

    layers.exposure = L.geoJSON(exposure as Parameters<typeof L.geoJSON>[0], {
      style: (feature) => {
        const props = feature?.properties ?? {};
        const assetId = String(props.asset_id ?? "");
        const link = linkMap[assetId];
        const isSelected = selectedSet.has(assetId);
        // Support both OSM (exact_flood_intersection) and KSEB (flood_exposed) bundles
        const isDirect = props.exact_flood_intersection || props.flood_exposed;
        const inCorridor = Boolean(props.corridor_group_id);
        const stateColor = restoredSet.has(assetId) ? STATE_COLOR.restored : link?.state ? STATE_COLOR[link.state] : null;
        const color = stateColor ?? (isSelected || inCorridor ? "#3B82F6" : isDirect ? "#F59E0B" : "#9CA3AF");
        return {
          color, weight: isSelected || inCorridor || link ? 4 : isDirect ? 2.5 : 1.5,
          opacity: isDirect || link ? 1 : 0.5,
          dashArray: isSelected ? "6 4" : undefined,
          fillColor: color, fillOpacity: 0.4,
        };
      },
      pointToLayer: (feature, latlng) => {
        const props = feature?.properties ?? {};
        const assetId = String(props.asset_id ?? "");
        const link = linkMap[assetId];
        const isDirect = props.exact_flood_intersection || props.flood_exposed;
        const inCorridor = Boolean(props.corridor_group_id);
        const isRestored = restoredSet.has(assetId);
        const stateColor = isRestored ? STATE_COLOR.restored : link?.state ? STATE_COLOR[link.state] : null;
        const color = stateColor ?? (inCorridor ? "#3B82F6" : isDirect ? "#F59E0B" : "#9CA3AF");
        return L.circleMarker(latlng, { color, weight: isRestored ? 3 : 2, fillColor: color, fillOpacity: 0.8, radius: isRestored ? 9 : inCorridor ? 9 : isDirect ? 6 : 4 });
      },
      onEachFeature: (feature, layer) => {
        const props = feature?.properties ?? {};
        const assetId = String(props.asset_id ?? "");
        const link = linkMap[assetId];
        featureLayerMap.current.set(assetId, layer);
        // Rich label — prefer KSEB name/code over raw asset_id suffix
        const displayName = props.name ?? props.Location ?? assetId.split(".").pop() ?? assetId;
        const voltageStr = props.voltage_kv ? ` ${props.voltage_kv} kV` : "";
        const label = link
          ? `${link.order}. ${displayName}${voltageStr} → AC line L${link.proxyId}`
          : `${displayName}${voltageStr}`;
        if (link?.state) {
          (layer as ReturnType<typeof L.circleMarker>).bindTooltip(label, { permanent: true, direction: "top" });
        } else {
          (layer as ReturnType<typeof L.circleMarker>).bindTooltip(label, { sticky: true });
        }
        const popupContent = props.name
          ? `<strong>${props.name}</strong><br>${props.asset_role?.replace(/_/g, " ") ?? ""}<br>${voltageStr}${props.feeder_code ? " · " + props.feeder_code : ""}${props.length_km ? "<br>" + Number(props.length_km).toFixed(1) + " km" : ""}`
          : `<strong>${props.asset_role ?? "asset"}</strong><br>Distance to flood: ${props.distance_to_flood_m ?? "-"} m`;
        (layer as ReturnType<typeof L.circleMarker>).bindPopup(popupContent);
        if (onAssetClick) {
          layer.on("click", () => onAssetClick(assetId));
        }
      },
    }).addTo(map);

    if (sentinelUrl) {
      const [west, south, east, north] = bbox;
      layers.sentinel = L.imageOverlay(sentinelUrl, [[south, west], [north, east]], { opacity: 0.6 }).addTo(map);
    }
  }

  useEffect(() => {
    if (!mapRef.current) return;
    import("leaflet").then((leaflet) => {
      const L = leaflet.default ?? (leaflet as unknown as typeof import("leaflet"));
      rebuildLayers(L);
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [flood, exposure, selectedIds, mappingLinks, sentinelUrl, restoredAssetIds]);

  useEffect(() => {
    if (!zoomToAssetId || !mapRef.current) return;
    import("leaflet").then((leaflet) => {
      const L = leaflet.default ?? (leaflet as unknown as typeof import("leaflet"));
      const map = mapRef.current as ReturnType<typeof L.map>;

      // Try Leaflet layer first (already rendered on map)
      const layer = featureLayerMap.current.get(zoomToAssetId);
      if (layer) {
        const bounds = (layer as { getBounds?: () => unknown }).getBounds?.();
        if (bounds) {
          map.fitBounds(bounds as Parameters<typeof map.fitBounds>[0], { padding: [50, 50], maxZoom: 12 });
        } else {
          const latlng = (layer as { getLatLng?: () => unknown }).getLatLng?.();
          if (latlng) map.setView(latlng as Parameters<typeof map.setView>[0], 12);
        }
        (layer as { openPopup?: () => void }).openPopup?.();
        return;
      }

      // Fallback: compute bbox from GeoJSON coordinates in the exposure prop
      const feature = exposure?.features?.find((f) => String(f.properties?.asset_id) === zoomToAssetId);
      if (!feature) return;
      const coords: number[][] = [];
      const flatten = (c: unknown): void => {
        if (!c) return;
        if (typeof (c as number[][])[0]?.[0] === "number") (c as number[][]).forEach((p) => coords.push(p));
        else (c as unknown[]).forEach((sub) => flatten(sub));
      };
      flatten(feature.geometry?.coordinates);
      if (!coords.length) return;
      const lons = coords.map((c) => c[0]);
      const lats = coords.map((c) => c[1]);
      const sw = L.latLng(Math.min(...lats), Math.min(...lons));
      const ne = L.latLng(Math.max(...lats), Math.max(...lons));
      map.fitBounds(L.latLngBounds(sw, ne), { padding: [50, 50], maxZoom: 12 });
    });
  }, [zoomToAssetId, exposure]);

  return (
    <div ref={containerRef} style={{ width: "100%", height: "100%", borderRadius: 8, overflow: "hidden" }} />
  );
}
