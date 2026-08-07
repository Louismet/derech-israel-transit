import { describe, expect, it } from 'vitest';

import { formatTransfers } from './format';

describe('Hebrew transit formatting', () => {
  it('uses natural Hebrew for transfer counts', () => {
    expect(formatTransfers(0)).toBe('ללא החלפות');
    expect(formatTransfers(1)).toBe('החלפה אחת');
    expect(formatTransfers(3)).toBe('3 החלפות');
  });
});
