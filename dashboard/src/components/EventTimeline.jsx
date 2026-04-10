import { useState, useEffect } from 'react';
import { Clock, Filter } from 'lucide-react';
import { fetchEvents } from '../utils/api';

const TIER_COLORS = {
  CRITICAL: '#ef4444',
  HIGH: '#f97316',
  MEDIUM: '#eab308',
  LOW: '#6b7280',
};

const TYPE_ICONS = {
  fire: '🔥',
  smoke: '💨',
  intrusion: '⚠️',
};

function formatTime(ts) {
  if (!ts) return '';
  const d = new Date(ts * 1000);
  return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

export default function EventTimeline({ liveEvents }) {
  const [events, setEvents] = useState([]);
  const [filter, setFilter] = useState({ type: '', tier: '' });

  // Load historical events on mount
  useEffect(() => {
    fetchEvents({ limit: 100 })
      .then((data) => setEvents(data.events || []))
      .catch(() => {});
  }, []);

  // Merge live events
  const allEvents = [...liveEvents, ...events].slice(0, 200);

  const filtered = allEvents.filter((e) => {
    if (filter.type && e.type !== filter.type) return false;
    if (filter.tier && e.tier !== filter.tier) return false;
    return true;
  });

  return (
    <div className="event-timeline">
      <h2><Clock size={20} /> Event Timeline</h2>

      <div className="filters">
        <Filter size={16} />
        <select value={filter.type} onChange={(e) => setFilter((f) => ({ ...f, type: e.target.value }))}>
          <option value="">All Types</option>
          <option value="intrusion">Intrusion</option>
          <option value="fire">Fire</option>
          <option value="smoke">Smoke</option>
        </select>
        <select value={filter.tier} onChange={(e) => setFilter((f) => ({ ...f, tier: e.target.value }))}>
          <option value="">All Tiers</option>
          <option value="CRITICAL">Critical</option>
          <option value="HIGH">High</option>
          <option value="MEDIUM">Medium</option>
          <option value="LOW">Low</option>
        </select>
      </div>

      <div className="timeline-list">
        {filtered.length === 0 && (
          <div className="empty-state">No events yet. System is monitoring...</div>
        )}
        {filtered.map((event, idx) => (
          <div key={`${event.ts}-${idx}`} className="timeline-item">
            <div
              className="tier-dot"
              style={{ backgroundColor: TIER_COLORS[event.tier] || '#6b7280' }}
            />
            <div className="event-content">
              <div className="event-header">
                <span className="event-icon">{TYPE_ICONS[event.type] || '📋'}</span>
                <span className="event-type">{event.type?.toUpperCase()}</span>
                <span className={`tier-badge tier-${event.tier?.toLowerCase()}`}>
                  {event.tier}
                </span>
                <span className="event-time">{formatTime(event.ts)}</span>
              </div>
              <div className="event-details">
                Stream {event.stream_id ?? '?'}
                {event.zone_name && ` · ${event.zone_name}`}
                {event.confidence && ` · Conf: ${(event.confidence * 100).toFixed(0)}%`}
                {event.track_id && ` · Track #${event.track_id}`}
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
