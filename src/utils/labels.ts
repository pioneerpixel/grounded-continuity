import type { ExposureLevel } from '../types/scanner';

export const EXPOSURE_LABELS: Record<ExposureLevel, string> = {
  high: 'High',
  moderate: 'Moderate',
  low: 'Low',
  unknown: 'Unknown',
};
