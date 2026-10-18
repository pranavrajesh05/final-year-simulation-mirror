import { notFound } from "next/navigation";
import { getEvent, getEvents, getNetwork } from "@/lib/api";
import EventDashboard from "./EventDashboard";

export const instant = false;

interface PageProps {
  params: Promise<{ id: string }>;
}

export default async function EventPage({ params }: PageProps) {
  const { id } = await params;

  const [events, event, network] = await Promise.all([
    getEvents().catch(() => []),
    getEvent(id).catch(() => null),
    getNetwork().catch(() => null),
  ]);

  if (!event) notFound();

  const summary = events.find((e) => e.event_id === id) ?? null;

  return <EventDashboard eventId={id} event={event} summary={summary} network={network} />;
}
