import { useSyncExternalStore } from "react";

/**
 * Context_Inspector selection state (design §3.4, §4.1, Req 11.4, 15.2).
 *
 * A module-level store read with `useSyncExternalStore`, the same pattern as
 * `data/RunStore.ts`. Selecting an artifact header sets `selectedArtifact`
 * and opens the inspector; the shell reads `open` to show the side panel
 * (or the drawer on narrow screens).
 *
 * `open` is the effective docked state. The user's preference is persisted to
 * `localStorage["wraptrace.inspector.expanded"]` (`"1"`/`"0"`) only by explicit
 * toggles (`toggleInspector` / `setInspectorOpen`). Pages that need the panel
 * visible (Investigation_Workspace) call `holdInspectorExpanded()`, which
 * forces `open` while held without touching the stored preference.
 *
 * State objects are replaced on every change so subscribers see a new
 * reference only when something actually changed.
 */

export interface SelectedArtifact {
  runId: string;
  id: string;
}

export interface InspectorState {
  selectedArtifact: SelectedArtifact | null;
  /** Effective expanded state (preference, selection, or a page hold). */
  open: boolean;
}

export const INSPECTOR_STORAGE_KEY = "wraptrace.inspector.expanded";

function readStoredExpanded(): boolean {
  try {
    if (typeof window === "undefined" || !window.localStorage) return true;
    const raw = window.localStorage.getItem(INSPECTOR_STORAGE_KEY);
    if (raw === "0") return false;
    // Missing or invalid values fall back to the default (expanded).
    return true;
  } catch {
    return true;
  }
}

function writeStoredExpanded(expanded: boolean): void {
  try {
    if (typeof window === "undefined" || !window.localStorage) return;
    window.localStorage.setItem(INSPECTOR_STORAGE_KEY, expanded ? "1" : "0");
  } catch {
    // Storage may be unavailable (private mode, quota); the in-memory state still applies.
  }
}

/** The user's own expanded/collapsed choice, independent of page holds. */
let preferred = readStoredExpanded();
let holds = 0;

let state: InspectorState = { selectedArtifact: null, open: preferred };
const listeners = new Set<() => void>();

function setState(next: InspectorState): void {
  if (
    next.open === state.open &&
    next.selectedArtifact?.runId === state.selectedArtifact?.runId &&
    next.selectedArtifact?.id === state.selectedArtifact?.id
  ) {
    return;
  }
  state = next;
  for (const listener of listeners) listener();
}

function effectiveOpen(): boolean {
  return holds > 0 || preferred;
}

export function getInspectorState(): InspectorState {
  return state;
}

export function subscribeInspector(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

/**
 * Selects an artifact (or clears with `null`). Selecting opens the inspector
 * for this session; it does not change the persisted preference.
 */
export function selectArtifact(artifact: SelectedArtifact | null): void {
  setState({
    selectedArtifact: artifact ? { runId: artifact.runId, id: artifact.id } : null,
    open: artifact ? true : state.open,
  });
}

/** Explicit user choice: updates and persists the preference. */
export function setInspectorOpen(open: boolean): void {
  preferred = open;
  writeStoredExpanded(open);
  setState({ ...state, open: effectiveOpen() });
}

export function toggleInspector(): void {
  setInspectorOpen(!state.open);
}

/**
 * Forces the inspector expanded until the returned release is called, without
 * overwriting the persisted preference. Holds are refcounted and the release
 * is idempotent.
 */
export function holdInspectorExpanded(): () => void {
  holds += 1;
  setState({ ...state, open: true });
  let released = false;
  return () => {
    if (released) return;
    released = true;
    holds = Math.max(0, holds - 1);
    setState({ ...state, open: effectiveOpen() });
  };
}

/** Test helper: restores the initial state (re-reading the stored preference). */
export function resetInspector(): void {
  holds = 0;
  preferred = readStoredExpanded();
  setState({ selectedArtifact: null, open: preferred });
}

export interface UseInspector extends InspectorState {
  select: (artifact: SelectedArtifact | null) => void;
  setOpen: (open: boolean) => void;
  toggle: () => void;
}

export function useInspector(): UseInspector {
  const current = useSyncExternalStore(subscribeInspector, getInspectorState, getInspectorState);
  return {
    selectedArtifact: current.selectedArtifact,
    open: current.open,
    select: selectArtifact,
    setOpen: setInspectorOpen,
    toggle: toggleInspector,
  };
}
