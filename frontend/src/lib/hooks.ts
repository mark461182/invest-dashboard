"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { api } from "./api";

interface UseApiResult<T> {
  data: T | null;
  error: string | null;
  loading: boolean;
  refetch: () => void;
}

/** 간단한 클라이언트 fetch 훅. path가 null이면 대기. refreshMs로 폴링. */
export function useApi<T>(path: string | null, opts?: { refreshMs?: number }): UseApiResult<T> {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState<boolean>(path != null);
  const [tick, setTick] = useState(0);
  const aliveRef = useRef(true);

  const refetch = useCallback(() => setTick((t) => t + 1), []);

  useEffect(() => {
    aliveRef.current = true;
    if (path == null) {
      setLoading(false);
      return;
    }
    let cancelled = false;
    setLoading(data == null);

    const load = async () => {
      try {
        const result = await api<T>(path);
        if (!cancelled && aliveRef.current) {
          setData(result);
          setError(null);
        }
      } catch (e) {
        if (!cancelled && aliveRef.current) {
          setError(e instanceof Error ? e.message : String(e));
        }
      } finally {
        if (!cancelled && aliveRef.current) setLoading(false);
      }
    };

    void load();
    let interval: ReturnType<typeof setInterval> | undefined;
    if (opts?.refreshMs) {
      interval = setInterval(load, opts.refreshMs);
    }
    return () => {
      cancelled = true;
      aliveRef.current = false;
      if (interval) clearInterval(interval);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, tick, opts?.refreshMs]);

  return { data, error, loading, refetch };
}
