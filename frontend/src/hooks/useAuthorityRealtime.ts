import { useEffect, useRef, useState } from "react";
import { api, unwrap } from "../services/api";
import { dispatchAuthorityEvent, streamUrl } from "../services/realtime.service";
import type { ApiEnvelope, AuthorityRealtimeEvent } from "../types";

/**
 * Live authority updates over SSE. Falls back to polling the recent-events
 * endpoint if EventSource is not connected. Never does a full page refresh.
 */
export function useAuthorityRealtime(onEvent?: (event: AuthorityRealtimeEvent) => void) {
  const [connected, setConnected] = useState(false);
  const [lastEvent, setLastEvent] = useState<AuthorityRealtimeEvent | null>(null);
  const cursorRef = useRef(0);
  const handlerRef = useRef(onEvent);
  handlerRef.current = onEvent;

  useEffect(() => {
    let source: EventSource | null = null;
    let pollTimer: number | null = null;
    let closed = false;

    const handleEvent = (event: AuthorityRealtimeEvent) => {
      if (!event || event.seq) {
        if (event?.seq && event.seq <= cursorRef.current) return;
        if (event?.seq) cursorRef.current = event.seq;
      }
      setLastEvent(event);
      dispatchAuthorityEvent(event);
      handlerRef.current?.(event);
    };

    const poll = async () => {
      try {
        const events = await unwrap(
          api.get<ApiEnvelope<AuthorityRealtimeEvent[]>>("/events/authority/recent", {
            params: { since: cursorRef.current },
          }),
        );
        events.forEach(handleEvent);
      } catch {
        // The next poll tries again.
      }
    };

    const startPolling = () => {
      if (pollTimer !== null) return;
      void poll();
      pollTimer = window.setInterval(() => void poll(), 12000);
    };

    const connect = () => {
      if (closed || typeof EventSource === "undefined") {
        startPolling();
        return;
      }
      const token = streamUrl();
      if (token.endsWith("access_token=")) {
        startPolling();
        return;
      }
      source = new EventSource(token);
      source.onopen = () => setConnected(true);
      const eventTypes = [
        "critical_ticket",
        "hotspot_escalation",
        "overdue_repair",
        "ticket_reopened",
        "repair_verification_failed",
        "ticket_escalated",
        "inspection_requested",
      ];
      eventTypes.forEach((type) => {
        source?.addEventListener(type, (raw) => {
          try {
            handleEvent(JSON.parse((raw as MessageEvent).data) as AuthorityRealtimeEvent);
          } catch {
            // Ignore malformed events.
          }
        });
      });
      source.onerror = () => {
        setConnected(false);
        source?.close();
        source = null;
        startPolling();
        if (!closed) window.setTimeout(connect, 15000);
      };
    };

    connect();
    return () => {
      closed = true;
      source?.close();
      if (pollTimer !== null) window.clearInterval(pollTimer);
    };
  }, []);

  return { connected, lastEvent };
}
