const API_BASE = import.meta.env.VITE_API_URL || 'http://localhost:8000';
const WS_BASE = import.meta.env.VITE_WS_URL || 'ws://localhost:8000';

export async function fetchEvents({ limit = 100, type, tier, streamId, since } = {}) {
  const params = new URLSearchParams();
  params.set('limit', limit);
  if (type) params.set('type', type);
  if (tier) params.set('tier', tier);
  if (streamId !== undefined) params.set('stream_id', streamId);
  if (since) params.set('since', since);
  const res = await fetch(`${API_BASE}/api/events?${params}`);
  return res.json();
}

export async function fetchEventStats(since) {
  const params = since ? `?since=${since}` : '';
  const res = await fetch(`${API_BASE}/api/events/stats${params}`);
  return res.json();
}

export async function fetchZones() {
  const res = await fetch(`${API_BASE}/api/zones`);
  return res.json();
}

export async function updateZones(zonesData) {
  const res = await fetch(`${API_BASE}/api/zones`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(zonesData),
  });
  return res.json();
}

export async function deleteZone(zoneId) {
  const res = await fetch(`${API_BASE}/api/zones/${zoneId}`, { method: 'DELETE' });
  return res.json();
}

export async function fetchSnapshots({ limit = 50, date } = {}) {
  const params = new URLSearchParams();
  params.set('limit', limit);
  if (date) params.set('date', date);
  const res = await fetch(`${API_BASE}/api/snapshots?${params}`);
  return res.json();
}

export async function fetchHealth() {
  const res = await fetch(`${API_BASE}/api/health`);
  return res.json();
}

export function connectWebSocket(onMessage) {
  const ws = new WebSocket(`${WS_BASE}/ws/events`);
  ws.onmessage = (e) => {
    try {
      const data = JSON.parse(e.data);
      onMessage(data);
    } catch { /* ignore */ }
  };
  ws.onclose = () => {
    setTimeout(() => connectWebSocket(onMessage), 3000);
  };
  return ws;
}
