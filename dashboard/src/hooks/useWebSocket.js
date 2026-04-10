import { useEffect, useRef, useCallback, useState } from 'react';
import { connectWebSocket } from '../utils/api';

export function useWebSocket() {
  const wsRef = useRef(null);
  const [liveEvents, setLiveEvents] = useState([]);

  const handleMessage = useCallback((data) => {
    setLiveEvents((prev) => [data, ...prev].slice(0, 200));
  }, []);

  useEffect(() => {
    wsRef.current = connectWebSocket(handleMessage);
    return () => {
      if (wsRef.current) wsRef.current.close();
    };
  }, [handleMessage]);

  const clearEvents = useCallback(() => setLiveEvents([]), []);

  return { liveEvents, clearEvents };
}
