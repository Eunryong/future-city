import { describe, it, expect } from 'vitest';
import { pickText } from '../src/i18n/messages';

describe('pickText', () => {
  it('picks localized text by locale', () => {
    expect(pickText({ en: 'Hello', ko: '안녕' }, 'en')).toBe('Hello');
    expect(pickText({ en: 'Hello', ko: '안녕' }, 'ko')).toBe('안녕');
    expect(pickText('plain text', 'en')).toBe('plain text');
    expect(pickText(null, 'en')).toBe('');
  });
});
