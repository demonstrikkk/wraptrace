import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import type { HealthResponse } from "../types/api";
import { liveClient, type WarpTraceClient } from "../api/client";

export type DataMode = "probing" | "live" | "demo";

interface DataModeContextValue {
  mode: DataMode;
  client: WarpTraceClient;
  health: HealthResponse | null;
  isDemo: boolean;
  isLive: boolean;
  probing: boolean;
  probeError: string | null;
  retryLive: () => Promise<boolean>;
}

const DataModeContext = createContext<DataModeContextValue | null>(null);

function describeError(error: unknown): string {
  if (error instanceof Error && error.message) return error.message;
  return "The live API did not respond";
}

export function DataModeProvider({ children }: { children: ReactNode }) {
  const [mode, setMode] = useState<DataMode>("probing");
  const [client, setClient] = useState<WarpTraceClient>(liveClient);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [probeError, setProbeError] = useState<string | null>(null);
  const [probing, setProbing] = useState(false);
  const mounted = useRef(true);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const activateDemo = useCallback(async (reason: string) => {
    try {
      const [{ mockClient }, { demoHealth }] = await Promise.all([
        import("../api/mock/mockClient"),
        import("../api/mock/data/mockData"),
      ]);
      if (!mounted.current) return;
      setClient(mockClient);
      setHealth(demoHealth);
      setProbeError(reason);
      setMode("demo");
    } catch (error) {
      if (!mounted.current) return;
      setProbeError(`${reason} · demo data failed to load: ${describeError(error)}`);
      setHealth(null);
      setMode("demo");
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), 4_000);

    liveClient
      .getHealth(controller.signal)
      .then((payload) => {
        if (cancelled) return;
        if (payload.ok === false) {
          throw new Error("The live API reported an unhealthy state");
        }
        setClient(liveClient);
        setHealth(payload);
        setProbeError(null);
        setMode("live");
      })
      .catch((error: unknown) => {
        if (cancelled) return;
        setClient(liveClient);
        setHealth(null);
        setMode("probing");
        void activateDemo(describeError(error));
      })
      .finally(() => window.clearTimeout(timer));

    return () => {
      cancelled = true;
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [activateDemo]);

  const retryLive = useCallback(async (): Promise<boolean> => {
    if (probing) return mode === "live";
    setProbing(true);
    setProbeError(null);
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), 4_000);
    try {
      const payload = await liveClient.getHealth(controller.signal);
      if (payload.ok === false) throw new Error("The live API reported an unhealthy state");
      if (!mounted.current) return false;
      setClient(liveClient);
      setHealth(payload);
      setMode("live");
      return true;
    } catch (error) {
      if (!mounted.current) return false;
      await activateDemo(describeError(error));
      return false;
    } finally {
      window.clearTimeout(timer);
      if (mounted.current) setProbing(false);
    }
  }, [activateDemo, mode, probing]);

  const value = useMemo<DataModeContextValue>(
    () => ({
      mode,
      client,
      health,
      isDemo: mode === "demo",
      isLive: mode === "live",
      probing,
      probeError,
      retryLive,
    }),
    [mode, client, health, probing, probeError, retryLive],
  );

  return <DataModeContext.Provider value={value}>{children}</DataModeContext.Provider>;
}

export function useDataMode(): DataModeContextValue {
  const context = useContext(DataModeContext);
  if (!context) throw new Error("useDataMode must be used within DataModeProvider");
  return context;
}
