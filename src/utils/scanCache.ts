import type { DomainScanResult, LookupKey } from '../types/scanner';
import { isObject, readStored, removeStored, writeStored } from './storage';

const KEY = 'grounded-continuity:scans:v1';
const LIFETIME_MS = 24 * 60 * 60 * 1000;
const LOOKUP_KEYS: readonly LookupKey[] = ['mx', 'ns', 'txt', 'dmarc'];

function isLookup(value: unknown, key: LookupKey): boolean {
  if (!isObject(value) || value.key !== key) return false;
  if (value.outcome === 'empty' || value.outcome === 'nxdomain') return true;
  const { records } = value;
  return (
    value.outcome === 'answered' &&
    Array.isArray(records) &&
    records.every((record) => typeof record === 'string')
  );
}

/** A result is kept only if every lookup was answered and it is less than a day old. */
function isUsable(value: unknown, now: number): value is DomainScanResult {
  if (!isObject(value) || typeof value.domain !== 'string') return false;
  const { scannedAt, lookups } = value;
  if (typeof scannedAt !== 'string' || !isObject(lookups)) return false;
  const age = now - Date.parse(scannedAt);
  return (
    age >= 0 && age < LIFETIME_MS && LOOKUP_KEYS.every((key) => isLookup(lookups[key], key))
  );
}

export function readSavedResults(): DomainScanResult[] {
  const stored = readStored(KEY);
  if (!isObject(stored)) return [];
  const now = Date.now();
  return Object.values(stored).filter((value) => isUsable(value, now));
}

export function saveResult(result: DomainScanResult): void {
  if (!isUsable(result, Date.now())) return;
  // Business names are not needed to skip a lookup, so they are not kept.
  const entry = { ...result, companyName: null };
  const others = readSavedResults()
    .filter(({ domain }) => domain !== result.domain)
    .sort((a, b) => b.scannedAt.localeCompare(a.scannedAt));
  const entries = [entry, ...others];
  // When storage is full, the oldest results make way.
  while (entries.length > 0) {
    if (writeStored(KEY, Object.fromEntries(entries.map((item) => [item.domain, item])))) return;
    entries.splice(Math.floor(entries.length * 0.75));
  }
}

/** Results past their 24 hours are erased, not just ignored. */
export function dropOldResults(): void {
  if (readStored(KEY) === null) return;
  const entries = readSavedResults().map((item) => [item.domain, item]);
  if (entries.length === 0) removeStored(KEY);
  else writeStored(KEY, Object.fromEntries(entries));
}

export function clearSavedResults(): boolean {
  return removeStored(KEY);
}
