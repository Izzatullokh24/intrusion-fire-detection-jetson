import { useState, useEffect } from 'react';
import { MapPin, Plus, Trash2, Save } from 'lucide-react';
import { fetchZones, updateZones, deleteZone } from '../utils/api';

const EMPTY_ZONE = {
  id: '',
  name: '',
  stream_id: 0,
  polygon: [[0, 0], [640, 0], [640, 480], [0, 480]],
  mode: 'scheduled',
  schedule: { restricted_from: '20:00', restricted_until: '07:00' },
  alert_tier: 'MEDIUM',
};

export default function ZoneEditor() {
  const [zones, setZones] = useState([]);
  const [editing, setEditing] = useState(null);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState('');

  useEffect(() => {
    fetchZones()
      .then((data) => setZones(data.zones || []))
      .catch(() => {});
  }, []);

  const handleSave = async () => {
    setSaving(true);
    try {
      await updateZones({ zones });
      setMessage('Zones saved successfully');
      setTimeout(() => setMessage(''), 3000);
    } catch {
      setMessage('Failed to save zones');
    }
    setSaving(false);
  };

  const handleAdd = () => {
    const newZone = {
      ...EMPTY_ZONE,
      id: `zone_${Date.now()}`,
      name: `New Zone ${zones.length + 1}`,
    };
    setZones([...zones, newZone]);
    setEditing(zones.length);
  };

  const handleDelete = async (idx) => {
    const zone = zones[idx];
    if (zone.id) {
      try { await deleteZone(zone.id); } catch { /* continue */ }
    }
    setZones(zones.filter((_, i) => i !== idx));
    setEditing(null);
  };

  const updateField = (idx, field, value) => {
    setZones(zones.map((z, i) => {
      if (i !== idx) return z;
      if (field.startsWith('schedule.')) {
        const sField = field.split('.')[1];
        return { ...z, schedule: { ...z.schedule, [sField]: value } };
      }
      return { ...z, [field]: value };
    }));
  };

  return (
    <div className="zone-editor">
      <div className="section-header">
        <h2><MapPin size={20} /> Zone Configuration</h2>
        <div className="section-actions">
          <button onClick={handleAdd} className="btn btn-secondary">
            <Plus size={16} /> Add Zone
          </button>
          <button onClick={handleSave} className="btn btn-primary" disabled={saving}>
            <Save size={16} /> {saving ? 'Saving...' : 'Save All'}
          </button>
        </div>
      </div>

      {message && <div className="toast">{message}</div>}

      <div className="zone-list">
        {zones.map((zone, idx) => (
          <div key={zone.id || idx} className={`zone-card ${editing === idx ? 'editing' : ''}`}>
            <div className="zone-card-header" onClick={() => setEditing(editing === idx ? null : idx)}>
              <div>
                <strong>{zone.name}</strong>
                <span className={`tier-badge tier-${zone.alert_tier?.toLowerCase()}`}>
                  {zone.alert_tier}
                </span>
                <span className="zone-mode">{zone.mode}</span>
              </div>
              <span className="zone-stream">Stream {zone.stream_id}</span>
            </div>

            {editing === idx && (
              <div className="zone-form">
                <div className="form-row">
                  <label>ID</label>
                  <input value={zone.id} onChange={(e) => updateField(idx, 'id', e.target.value)} />
                </div>
                <div className="form-row">
                  <label>Name</label>
                  <input value={zone.name} onChange={(e) => updateField(idx, 'name', e.target.value)} />
                </div>
                <div className="form-row">
                  <label>Stream ID</label>
                  <input type="number" value={zone.stream_id}
                    onChange={(e) => updateField(idx, 'stream_id', parseInt(e.target.value) || 0)} />
                </div>
                <div className="form-row">
                  <label>Mode</label>
                  <select value={zone.mode} onChange={(e) => updateField(idx, 'mode', e.target.value)}>
                    <option value="always_restricted">Always Restricted</option>
                    <option value="scheduled">Scheduled</option>
                  </select>
                </div>
                {zone.mode === 'scheduled' && (
                  <>
                    <div className="form-row">
                      <label>Restricted From</label>
                      <input type="time" value={zone.schedule?.restricted_from || ''}
                        onChange={(e) => updateField(idx, 'schedule.restricted_from', e.target.value)} />
                    </div>
                    <div className="form-row">
                      <label>Restricted Until</label>
                      <input type="time" value={zone.schedule?.restricted_until || ''}
                        onChange={(e) => updateField(idx, 'schedule.restricted_until', e.target.value)} />
                    </div>
                  </>
                )}
                <div className="form-row">
                  <label>Alert Tier</label>
                  <select value={zone.alert_tier} onChange={(e) => updateField(idx, 'alert_tier', e.target.value)}>
                    <option value="CRITICAL">Critical</option>
                    <option value="HIGH">High</option>
                    <option value="MEDIUM">Medium</option>
                    <option value="LOW">Low</option>
                  </select>
                </div>
                <div className="form-row">
                  <label>Polygon (JSON)</label>
                  <input value={JSON.stringify(zone.polygon)}
                    onChange={(e) => {
                      try { updateField(idx, 'polygon', JSON.parse(e.target.value)); } catch { /* ignore */ }
                    }} />
                </div>
                <button onClick={() => handleDelete(idx)} className="btn btn-danger">
                  <Trash2 size={16} /> Delete Zone
                </button>
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
