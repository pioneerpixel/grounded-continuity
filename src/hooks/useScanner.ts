import { useCallback, useEffect, useReducer, useRef } from 'react';
import type {
  ContinuityBrief,
  RejectedInput,
  ScanCounts,
  WorkerCommand,
  WorkerMessage,
} from '../types/scanner';
import { analyzeDomain } from '../utils/analyzer';
import { dropOldResults, readSavedResults, saveResult } from '../utils/scanCache';

type ScanStatus = 'idle' | 'scanning' | 'finished' | 'cancelled' | 'failed';

export interface ScanState {
  status: ScanStatus;
  scanId: string | null;
  counts: ScanCounts;
  briefs: ContinuityBrief[];
  rejected: RejectedInput[];
  duplicatesRemoved: number;
}

type ScanAction =
  | { type: 'started'; scanId: string }
  | { type: 'message'; message: WorkerMessage }
  | { type: 'failed' };

const INITIAL_STATE: ScanState = {
  status: 'idle',
  scanId: null,
  counts: { completedDomains: 0, totalDomains: 0, completedQueries: 0, totalQueries: 0 },
  briefs: [],
  rejected: [],
  duplicatesRemoved: 0,
};

function reducer(state: ScanState, action: ScanAction): ScanState {
  if (action.type === 'started') {
    return { ...INITIAL_STATE, status: 'scanning', scanId: action.scanId };
  }
  if (action.type === 'failed') return { ...state, status: 'failed' };

  const { message } = action;
  // A message from an earlier scan can still be on its way when a new one starts.
  if (message.scanId !== state.scanId) return state;

  if (message.type === 'DOMAIN_COMPLETE') {
    return { ...state, briefs: [...state.briefs, analyzeDomain(message.result)] };
  }
  const { completedDomains, totalDomains, completedQueries, totalQueries } = message;
  const counts = { completedDomains, totalDomains, completedQueries, totalQueries };
  if (message.type === 'SCAN_PROGRESS') return { ...state, counts };
  return {
    ...state,
    counts,
    status: message.type === 'SCAN_FINISHED' ? 'finished' : 'cancelled',
    rejected: message.rejected,
    duplicatesRemoved: message.duplicatesRemoved,
  };
}

/** Runs scans in the web worker and turns each result into a brief. */
export function useScanner() {
  const [state, dispatch] = useReducer(reducer, INITIAL_STATE);
  const workerRef = useRef<Worker | null>(null);
  const hasFailedRef = useRef(false);

  useEffect(() => {
    dropOldResults();
    hasFailedRef.current = false;
    const worker = new Worker(new URL('../workers/dnsWorker.ts', import.meta.url), {
      type: 'module',
    });
    worker.addEventListener('message', (event: MessageEvent<WorkerMessage>) => {
      const { data } = event;
      if (data.type === 'DOMAIN_COMPLETE' && !data.isSaved) saveResult(data.result);
      dispatch({ type: 'message', message: data });
    });
    worker.addEventListener('error', () => {
      hasFailedRef.current = true;
      dispatch({ type: 'failed' });
    });
    workerRef.current = worker;
    return () => worker.terminate();
  }, []);

  const start = useCallback((input: string, ignoreSaved = false) => {
    // A worker that did not load never answers, so do not wait for it.
    if (hasFailedRef.current) return dispatch({ type: 'failed' });
    const scanId = crypto.randomUUID();
    dispatch({ type: 'started', scanId });
    const cachedResults = ignoreSaved ? [] : readSavedResults();
    const command: WorkerCommand = { type: 'START_SCAN', scanId, input, cachedResults };
    workerRef.current?.postMessage(command);
  }, []);

  const { scanId } = state;
  const cancel = useCallback(() => {
    if (!scanId) return;
    const command: WorkerCommand = { type: 'CANCEL_SCAN', scanId };
    workerRef.current?.postMessage(command);
  }, [scanId]);

  return { state, start, cancel };
}
