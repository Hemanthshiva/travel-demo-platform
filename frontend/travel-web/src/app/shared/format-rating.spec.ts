import { describe, expect, it } from 'vitest';
import { formatRating } from './format-rating';

describe('formatRating', () => {
  it('formats numeric strings returned for decimal API fields', () => {
    expect(formatRating('4.6')).toBe('4.6');
  });

  it('returns null for missing or invalid values', () => {
    expect(formatRating(null)).toBeNull();
    expect(formatRating('not-a-rating')).toBeNull();
  });
});
