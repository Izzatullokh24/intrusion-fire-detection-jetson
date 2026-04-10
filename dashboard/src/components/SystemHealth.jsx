import { useState, useEffect } from 'react';
import { Activity, Thermometer, Cpu, HardDrive } from 'lucide-react';
import { fetchHealth } from '../utils/api';

export default function SystemHealth() {
  const [stats, setStats] = useState(null);

  useEffect(() => {
    const load = () => fetchHealth().then(setStats).catch(() => {});
    load();
    const timer = setInterval(load, 5000);
    return () => clearInterval(timer);
  }, []);

  if (!stats) {
    return (
      <div className="system-health">
        <h2><Activity size={20} /> System Health</h2>
        <div className="loading">Loading system stats...</div>
      </div>
    );
  }

  const ramPct = stats.ram_total_mb > 0
    ? ((stats.ram_used_mb / stats.ram_total_mb) * 100).toFixed(0)
    : 0;

  const gpuTempClass = stats.gpu_temp_c > 80 ? 'temp-critical' :
    stats.gpu_temp_c > 65 ? 'temp-warn' : 'temp-ok';

  return (
    <div className="system-health">
      <h2><Activity size={20} /> System Health</h2>
      <div className="health-grid">
        <div className="health-card">
          <HardDrive size={24} />
          <div className="health-value">{stats.ram_used_mb} / {stats.ram_total_mb} MB</div>
          <div className="health-label">RAM ({ramPct}%)</div>
          <div className="progress-bar">
            <div className="progress-fill" style={{ width: `${ramPct}%` }} />
          </div>
        </div>

        <div className={`health-card ${gpuTempClass}`}>
          <Thermometer size={24} />
          <div className="health-value">{stats.gpu_temp_c}°C</div>
          <div className="health-label">GPU Temperature</div>
        </div>

        <div className="health-card">
          <Cpu size={24} />
          <div className="health-value cpu-value">{stats.cpu_str}</div>
          <div className="health-label">CPU Usage</div>
        </div>

        <div className="health-card">
          <Activity size={24} />
          <div className="health-value">{stats.uptime}</div>
          <div className="health-label">Uptime</div>
        </div>
      </div>
    </div>
  );
}
