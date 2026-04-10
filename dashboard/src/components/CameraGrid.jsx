import { useState, useEffect } from 'react';
import { Camera, AlertTriangle } from 'lucide-react';

const STREAM_LABELS = ['Camera 0 — Server Room', 'Camera 1 — Warehouse', 'Camera 2 — Entrance', 'Camera 3 — Parking'];

export default function CameraGrid({ liveEvents }) {
  const [streamAlerts, setStreamAlerts] = useState({});

  useEffect(() => {
    if (liveEvents.length === 0) return;
    const latest = liveEvents[0];
    const sid = latest.stream_id;
    if (sid === undefined) return;

    setStreamAlerts((prev) => ({
      ...prev,
      [sid]: { ...latest, fadeAt: Date.now() + 5000 },
    }));
  }, [liveEvents]);

  // Clear faded alerts
  useEffect(() => {
    const timer = setInterval(() => {
      setStreamAlerts((prev) => {
        const now = Date.now();
        const next = { ...prev };
        for (const k in next) {
          if (next[k].fadeAt < now) delete next[k];
        }
        return next;
      });
    }, 1000);
    return () => clearInterval(timer);
  }, []);

  return (
    <div className="camera-grid">
      <h2><Camera size={20} /> Live Camera Feeds</h2>
      <div className="grid-2x2">
        {[0, 1, 2, 3].map((i) => {
          const alert = streamAlerts[i];
          const tierClass = alert ? `alert-${alert.tier?.toLowerCase()}` : '';
          return (
            <div key={i} className={`camera-cell ${tierClass}`}>
              <div className="camera-header">
                <span>{STREAM_LABELS[i]}</span>
                {alert && (
                  <span className={`alert-badge tier-${alert.tier?.toLowerCase()}`}>
                    <AlertTriangle size={14} />
                    {alert.type?.toUpperCase()}
                  </span>
                )}
              </div>
              <div className="camera-placeholder">
                <Camera size={48} strokeWidth={1} />
                <p>Stream {i}</p>
                <p className="camera-uri">rtsp://localhost:8554/cam{i}</p>
              </div>
              {alert && (
                <div className={`camera-overlay tier-${alert.tier?.toLowerCase()}`}>
                  {alert.type === 'fire' && '🔥 FIRE DETECTED'}
                  {alert.type === 'smoke' && '💨 SMOKE DETECTED'}
                  {alert.type === 'intrusion' && `⚠️ INTRUSION: ${alert.zone_name || 'Zone'}`}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
