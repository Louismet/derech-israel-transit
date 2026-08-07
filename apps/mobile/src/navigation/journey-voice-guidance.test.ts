import type { NavigationLeg } from '@derech/contracts';
import { describe, expect, it } from 'vitest';

import { journeyVoiceInstruction, preferredHebrewVoice } from './journey-voice-guidance';

const baseLeg: NavigationLeg = {
  id: 'leg-1',
  mode: 'walk',
  from: 'המוצא',
  to: 'היעד',
  departureAt: '2026-08-07T08:00:00+03:00',
  arrivalAt: '2026-08-07T08:10:00+03:00',
  durationMinutes: 10,
  status: 'scheduled_only',
  instruction: 'לכו אל התחנה',
};

describe('journey voice guidance', () => {
  it('speaks the selected walking instruction and its segment length', () => {
    const instruction = journeyVoiceInstruction({
      ...baseLeg,
      steps: [
        { instruction: 'צאו לרחוב הראשי', distanceMeters: 120 },
        { instruction: 'פנו ימינה', distanceMeters: 80 },
      ],
    }, 0, 3, 1);

    expect(instruction).toEqual({
      key: 'leg-1:walk:1',
      text: 'שלב 1 מתוך 3. פנו ימינה. המשיכו כך לאורך 80 מטר.',
    });
  });

  it('uses the reviewed overview when OTP did not return walking steps', () => {
    expect(journeyVoiceInstruction(baseLeg, 0, 1, 0)?.text).toBe(
      'שלב 1 מתוך 1. לכו אל התחנה',
    );
  });

  it('speaks bus boarding, platform, direction and planned stop count', () => {
    const instruction = journeyVoiceInstruction({
      ...baseLeg,
      id: 'bus-44',
      mode: 'bus',
      line: '44',
      direction: 'מסוף כרמלית',
      platform: '2',
      from: 'אליפלט',
      to: 'יפו העתיקה',
      stops: [
        { name: 'תחנת אליפלט' },
        { name: 'כיכר השעון' },
        { name: 'יפו העתיקה' },
      ],
    }, 2, 3, 0);

    expect(instruction).toEqual({
      key: 'bus-44:transit',
      text: 'שלב 3 מתוך 3. עלו על אוטובוס קו 44 בתחנת אליפלט, מרציף 2 לכיוון מסוף כרמלית. רדו בתחנת יפו העתיקה לאחר 2 תחנות.',
    });
  });

  it('does not repeat the generic Israel Railways label as a line', () => {
    const instruction = journeyVoiceInstruction({
      ...baseLeg,
      id: 'rail',
      mode: 'rail',
      line: 'רכבת ישראל',
      from: 'תל אביב מרכז',
      to: 'חיפה מרכז',
    }, 1, 2, 0);

    expect(instruction?.text).toContain('עלו על רכבת ישראל בתחנת תל אביב מרכז');
    expect(instruction?.text).not.toContain('רכבת ישראל, קו רכבת ישראל');
  });

  it('labels light rail separately from buses and trains', () => {
    const instruction = journeyVoiceInstruction({
      ...baseLeg,
      id: 'tram',
      mode: 'light_rail',
      line: 'R1',
      from: 'יהודית',
      to: 'אליפלט',
    }, 0, 1, 0);

    expect(instruction?.text).toContain('הרכבת הקלה, קו R1');
  });

  it('prefers an enhanced Hebrew voice and accepts underscore locales', () => {
    const voices = [
      { identifier: 'en', language: 'en-US', quality: 'Enhanced' },
      { identifier: 'he-default', language: 'he_IL', quality: 'Default' },
      { identifier: 'he-enhanced', language: 'he-IL', quality: 'Enhanced' },
    ];
    expect(preferredHebrewVoice(voices)?.identifier).toBe('he-enhanced');
    expect(preferredHebrewVoice(voices.slice(0, 1))).toBeUndefined();
  });
});
