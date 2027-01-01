export type Locale = 'en' | 'ko';

export function pickText(
  text: { en: string; ko: string } | string | undefined | null,
  locale: Locale,
): string {
  if (!text) return '';
  if (typeof text === 'string') return text;
  return text[locale] ?? text.en ?? text.ko ?? '';
}
