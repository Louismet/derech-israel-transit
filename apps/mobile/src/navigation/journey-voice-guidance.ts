import type { NavigationLeg } from '@derech/contracts';

import { transitStopSequence } from './transit-stop-sequence';
import { walkingDistanceLabel, walkingStepProgress } from './walking-step-progress';

export interface JourneyVoiceInstruction {
  key: string;
  text: string;
}

interface AvailableVoice {
  identifier: string;
  language: string;
  quality?: string;
}

export function journeyVoiceInstruction(
  leg: NavigationLeg | undefined,
  legIndex: number,
  totalLegs: number,
  walkingStepIndex: number,
): JourneyVoiceInstruction | undefined {
  if (!leg) return undefined;

  const safeLegIndex = Math.max(0, Math.floor(Number.isFinite(legIndex) ? legIndex : 0));
  const safeTotal = Math.max(1, Math.floor(Number.isFinite(totalLegs) ? totalLegs : 1));
  const prefix = `שלב ${Math.min(safeLegIndex + 1, safeTotal)} מתוך ${safeTotal}.`;

  if (leg.mode === 'walk') {
    const progress = walkingStepProgress(leg, walkingStepIndex);
    if (!progress) {
      return {
        key: `${leg.id}:walk:overview`,
        text: reviewedSpeech(`${prefix} ${leg.instruction}`),
      };
    }
    return {
      key: `${leg.id}:walk:${progress.index}`,
      text: reviewedSpeech(
        `${prefix} ${progress.step.instruction}. המשיכו כך לאורך ${walkingDistanceLabel(progress.step.distanceMeters)}.`,
      ),
    };
  }

  const sequence = transitStopSequence(leg);
  const boardingStop = sequence?.stops[0]?.name ?? leg.from;
  const alightingStop = sequence?.stops.at(-1)?.name ?? leg.to;
  const platform = leg.platform?.trim() || sequence?.stops[0]?.platform;
  const directionLabel = leg.direction?.trim();
  const direction = directionLabel ? ` לכיוון ${directionLabel}` : '';
  const platformCopy = platform ? `, מרציף ${platform}` : '';
  const stopCountCopy = sequence
    ? ` לאחר ${spokenStopCount(sequence.stopCount)}`
    : '';

  return {
    key: `${leg.id}:transit`,
    text: reviewedSpeech(
      `${prefix} עלו על ${spokenMode(leg)} ${atStop(boardingStop)}${platformCopy}${direction}. רדו ${atStop(alightingStop)}${stopCountCopy}.`,
    ),
  };
}

export function preferredHebrewVoice<T extends AvailableVoice>(voices: T[]): T | undefined {
  const hebrew = voices.filter((voice) => normalizedLanguage(voice.language).startsWith('he'));
  return hebrew.find((voice) => voice.quality?.toLocaleLowerCase('en-US') === 'enhanced')
    ?? hebrew[0];
}

function spokenMode(leg: NavigationLeg) {
  const line = leg.line?.trim();
  if (leg.mode === 'bus') return line ? `אוטובוס קו ${line}` : 'האוטובוס';
  if (leg.mode === 'light_rail') return line ? `הרכבת הקלה, קו ${line}` : 'הרכבת הקלה';
  if (!line || normalizedLabel(line) === 'רכבת' || normalizedLabel(line) === 'רכבתישראל') {
    return 'רכבת ישראל';
  }
  return `רכבת ישראל, קו ${line}`;
}

function spokenStopCount(count: number) {
  return count === 1 ? 'תחנה אחת' : `${count} תחנות`;
}

function atStop(name: string) {
  const label = name.trim();
  const alreadyDescribesPlace = ['תחנת', 'מסוף', 'רציף'].some(
    (prefix) => label === prefix || label.startsWith(`${prefix} `),
  );
  return alreadyDescribesPlace ? `ב${label}` : `בתחנת ${label}`;
}

function normalizedLanguage(language: string) {
  return language.trim().replace('_', '-').toLocaleLowerCase('en-US');
}

function normalizedLabel(label: string) {
  return label.replace(/\s+/g, '').toLocaleLowerCase('he-IL');
}

function reviewedSpeech(value: string) {
  return value.replace(/[\u0000-\u001f\u007f]/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 500);
}
