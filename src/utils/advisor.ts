import { isObject, readStored, removeStored, writeStored } from './storage';

const KEY = 'grounded-continuity:advisor:v1';

export const ADVISOR_FIELDS = [
  { key: 'name', label: 'Your name', type: 'text', autoComplete: 'name' },
  { key: 'title', label: 'Title or company', type: 'text', autoComplete: 'organization' },
  { key: 'phone', label: 'Phone', type: 'tel', autoComplete: 'tel' },
  { key: 'email', label: 'Email', type: 'email', autoComplete: 'email' },
  { key: 'city', label: 'City', type: 'text', autoComplete: 'address-level2' },
] as const;

export const ADVISOR_MAX_LENGTH = 80;

export type Advisor = Record<(typeof ADVISOR_FIELDS)[number]['key'], string>;

export function readAdvisor(): Advisor {
  const stored = readStored(KEY);
  const text = (key: keyof Advisor) => {
    const value = isObject(stored) ? stored[key] : '';
    return typeof value === 'string' ? value.slice(0, ADVISOR_MAX_LENGTH) : '';
  };
  return {
    name: text('name'),
    title: text('title'),
    phone: text('phone'),
    email: text('email'),
    city: text('city'),
  };
}

export function saveAdvisor(advisor: Advisor): boolean {
  const isEmpty = Object.values(advisor).every((value) => !value);
  return isEmpty ? removeStored(KEY) : writeStored(KEY, advisor);
}
