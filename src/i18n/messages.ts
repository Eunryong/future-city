import type { components } from '../types';

export type Locale = 'en' | 'ko';

export type LocalizedText = components['schemas']['LocalizedText'];

export function pickText(
  text: LocalizedText | string | null | undefined,
  locale: Locale = 'en',
): string {
  if (!text) return '';
  if (typeof text === 'string') return text;
  return text[locale] || text.en || text.ko || '';
}
