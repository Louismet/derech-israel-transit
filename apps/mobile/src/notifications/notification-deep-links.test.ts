import { describe, expect, it } from 'vitest';

import {
  activeJourneyNotificationUrl,
  journeyPointNotificationUrl,
  NOTIFICATION_KIND,
  notificationDestination,
  safeIncomingAppPath,
  savedJourneyReminderContent,
  savedJourneyNotificationUrl,
} from './notification-deep-links';

const savedJourneyRef = '123e4567-e89b-42d3-a456-426614174000';

describe('notification deep links', () => {
  it('opens an exact journey report and safely encodes its official identifier', () => {
    const journeyPointId = 'jp:2026-08-07:trip/18:1';
    expect(journeyPointNotificationUrl(journeyPointId)).toBe(
      'derech:///(tabs)/(report)?journeyPointId=jp%3A2026-08-07%3Atrip%2F18%3A1',
    );
    expect(notificationDestination({
      kind: NOTIFICATION_KIND.journeyPoint,
      journeyPointId,
    })).toEqual({
      pathname: '/(tabs)/(report)',
      params: { journeyPointId },
    });
  });

  it('opens an active itinerary without adding route coordinates', () => {
    expect(activeJourneyNotificationUrl('otp-0-1786089600')).toBe(
      'derech:///active-trip?id=otp-0-1786089600',
    );
  });

  it('opens a saved journey through an opaque device-only reference', () => {
    const url = savedJourneyNotificationUrl(savedJourneyRef);
    expect(url).toBe(
      `derech:///(tabs)/(home)?savedJourneyRef=${savedJourneyRef}`,
    );
    expect(url).not.toContain('latitude');
    expect(url).not.toContain('longitude');
    expect(url).not.toContain('32.');
  });

  it('keeps recurring-journey notification content free of saved place labels', () => {
    const content = savedJourneyReminderContent(savedJourneyRef);
    expect(content.title).toBe('דרך · תזכורת לנסיעה קבועה');
    expect(content.data.savedJourneyRef).toBe(savedJourneyRef);
    expect(JSON.stringify(content)).not.toContain('יפו');
    expect(JSON.stringify(content)).not.toContain('32.');
  });

  it('ignores URL-only, malformed and ambiguous notification payloads', () => {
    expect(notificationDestination({ url: 'derech:///settings' })).toBeUndefined();
    expect(notificationDestination({
      kind: NOTIFICATION_KIND.journeyPoint,
      journeyPointId: ' jp-1',
    })).toBeUndefined();
    expect(notificationDestination({
      kind: NOTIFICATION_KIND.savedJourney,
      savedJourneyRef: '32.08000,34.78000:08:00',
    })).toBeUndefined();
  });

  it('rewrites only allowlisted native links and sends everything else home', () => {
    expect(safeIncomingAppPath(journeyPointNotificationUrl('jp:trip:1'))).toBe(
      '/(tabs)/(report)?journeyPointId=jp%3Atrip%3A1',
    );
    expect(safeIncomingAppPath(savedJourneyNotificationUrl(savedJourneyRef))).toBe(
      `/(tabs)/(home)?savedJourneyRef=${savedJourneyRef}`,
    );
    expect(safeIncomingAppPath('https://attacker.example/report?journeyPointId=jp-1')).toBe(
      '/(tabs)/(home)',
    );
    expect(safeIncomingAppPath('derech://attacker/(tabs)/(report)?journeyPointId=jp-1')).toBe(
      '/(tabs)/(home)',
    );
    expect(safeIncomingAppPath('not a url')).toBe('/(tabs)/(home)');
  });
});
