"use client";

import React, { useCallback, useEffect, useMemo } from "react";
import {
  ReactFlow, Background, Controls,
  type Node, type Edge, type NodeTypes,
  Handle, Position, useNodesState, useEdgesState,
  MarkerType, BackgroundVariant,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import type { NetworkSnapshot, NetworkInfo } from "@/lib/api";

interface BusNodeData extends Record<string, unknown> {
  busId: number;
  vm_pu: number | null;
  in_service: boolean;
  label: string;
}

function BusNode({ data }: { data: BusNodeData }) {
  const vm = data.vm_pu ?? 1.0;
  const color = !data.in_service ? "#EF4444"
    : vm < 0.94 ? "#F59E0B"
    : vm > 1.06 ? "#F59E0B"
    : "#10B981";
  return (
    <div style={{
      width: 34, height: 34, borderRadius: "50%",
      background: "#FFFFFF", border: `2px solid ${color}`,
      display: "flex", alignItems: "center", justifyContent: "center",
      fontSize: 9, fontWeight: 700, color: color, fontFamily: "monospace",
      transition: "all 0.4s ease",
    }}>
      <Handle type="target" position={Position.Left} style={{ opacity: 0, width: 0, height: 0 }} />
      <Handle type="source" position={Position.Right} style={{ opacity: 0, width: 0, height: 0 }} />
      <Handle type="target" position={Position.Top} style={{ opacity: 0, width: 0, height: 0 }} />
      <Handle type="source" position={Position.Bottom} style={{ opacity: 0, width: 0, height: 0 }} />
      {data.label}
    </div>
  );
}

const nodeTypes: NodeTypes = { bus: BusNode };

export interface NetworkFlowProps {
  networkInfo: NetworkInfo;
  snapshot?: NetworkSnapshot;
  highlight?: string[];
}

function lineColor(inService: boolean, loading: number | null, highlighted: boolean): string {
  if (!inService) return "#EF4444";
  if (highlighted) return "#F59E0B";
  if (loading !== null && loading > 90) return "#F59E0B";
  return "#10B981";
}

export default function NetworkFlow({ networkInfo, snapshot, highlight = [] }: NetworkFlowProps) {
  const { positions, elements } = networkInfo;

  // Stable key to avoid infinite rerender from new array references
  const highlightKey = highlight.join(",");
  const highlightSet = useMemo(() => new Set(highlight.map((h) => {
    const m = h.match(/line:(\d+)/);
    return m ? parseInt(m[1]) : null;
  }).filter(Boolean) as number[]), [highlightKey]); // eslint-disable-line react-hooks/exhaustive-deps

  const buildNodes = useCallback((): Node[] => {
    const buses = elements.buses as { id: number; name: string }[];
    return buses.map((bus) => {
      const pos = positions[String(bus.id)] ?? [0, 0];
      const snap = snapshot?.buses.find((b) => b.id === bus.id);
      return {
        id: `bus-${bus.id}`,
        type: "bus",
        position: { x: pos[0], y: pos[1] },
        data: {
          busId: bus.id,
          vm_pu: snap?.vm_pu ?? null,
          in_service: snap?.in_service ?? true,
          label: String(bus.id),
        } as BusNodeData,
        draggable: false,
      };
    });
  }, [elements, positions, snapshot]);

  const buildEdges = useCallback((): Edge[] => {
    const lines = elements.lines as { id: number; from_bus: number; to_bus: number; name: string }[];
    return lines.map((line) => {
      const snap = snapshot?.lines.find((l) => l.id === line.id);
      const inService = snap?.in_service ?? true;
      const loading = snap?.loading_percent ?? null;
      const isHighlighted = highlightSet.has(line.id);
      const color = lineColor(inService, loading, isHighlighted);
      const width = isHighlighted ? 3 : inService ? 1.5 : 2;
      return {
        id: `line-${line.id}`,
        source: `bus-${line.from_bus}`,
        target: `bus-${line.to_bus}`,
        animated: !inService && isHighlighted,
        style: { stroke: color, strokeWidth: width, strokeDasharray: inService ? undefined : "5 4" },
        markerEnd: { type: MarkerType.Arrow, color, width: 6, height: 6 },
        label: isHighlighted ? `L${line.id}` : undefined,
        labelStyle: { fill: color, fontSize: 9, fontWeight: 700 },
        labelBgStyle: { fill: "#FFFFFF", fillOpacity: 0.9 },
      };
    });
  }, [elements, snapshot, highlightKey]); // eslint-disable-line react-hooks/exhaustive-deps

  const [nodes, setNodes, onNodesChange] = useNodesState(buildNodes());
  const [edges, setEdges, onEdgesChange] = useEdgesState(buildEdges());

  useEffect(() => { setNodes(buildNodes()); }, [snapshot, buildNodes, setNodes]);
  useEffect(() => { setEdges(buildEdges()); }, [snapshot, highlightKey, buildEdges, setEdges]);

  return (
    <div style={{ height: "100%", minHeight: 360, background: "var(--bg)", borderRadius: 8, overflow: "hidden", border: "1px solid var(--border)" }}>
      <ReactFlow
        nodes={nodes}
        edges={edges}
        onNodesChange={onNodesChange}
        onEdgesChange={onEdgesChange}
        nodeTypes={nodeTypes}
        fitView
        fitViewOptions={{ padding: 0.1 }}
        proOptions={{ hideAttribution: true }}
        colorMode="light"
        panOnScroll
        zoomOnPinch
        style={{ background: "var(--surface)" }}
      >
        <Background variant={BackgroundVariant.Dots} gap={25} size={1} color="#E5E7EB" />
        <Controls showInteractive={false} />
      </ReactFlow>
    </div>
  );
}
