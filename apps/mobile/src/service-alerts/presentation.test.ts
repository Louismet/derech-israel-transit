import type { OfficialServiceAlertNotice } from '@derech/contracts';
import { expect, it } from 'vitest';

import {
  officialServiceAlertPresentation,
  visibleOfficialServiceAlerts,
} from './presentation';

const now = new Date('2026-08-07T08:00:00+03:00');

function alert(overrides: Partial<OfficialServiceAlertNotice> = {}): OfficialServiceAlertNotice {
  return {
    id: 'alert-1',
    kind: 'service_change',
    cause: 'OTHER_CAUSE',
    effect: 'NO_SERVICE',
    title: 'שינוי בשירות',
    description: 'הודעה כללית לקו',
    startsAt: '2026-08-07T07:00:00+03:00',
    endsAt: '2026-08-07T09:00:00+03:00',
    sourceLabel: 'הודעת שירות רשמית · משרד התחבורה',
    exactTripCancellation: false,
    ...overrides,
  };
}

it('keeps only current official notices and orders exact cancellations first', () => {
  expect(visibleOfficialServiceAlerts([
    alert({ id: 'generic' }),
    alert({
      id: 'expired',
      endsAt: '2026-08-07T08:00:00+03:00',
    }),
    alert({
      id: 'cancelled-trip',
      kind: 'trip_cancelled',
      exactTripCancellation: true,
    }),
  ], now).map((notice) => notice.id)).toEqual(['cancelled-trip', 'generic']);
});

it('distinguishes an exact trip cancellation from a generic service change', () => {
  expect(officialServiceAlertPresentation(alert({
    kind: 'trip_cancelled',
    exactTripCancellation: true,
  }))).toMatchObject({
    statusLabel: 'ביטול רשמי לנסיעה הזו',
    tone: 'danger',
  });
  expect(officialServiceAlertPresentation(alert())).toMatchObject({
    statusLabel: 'שינוי רשמי בשירות',
    tone: 'warning',
    safetyNote: 'ההודעה נוגעת לשירות, אך אינה מוכיחה שהנסיעה המסוימת בוטלה.',
  });
});
