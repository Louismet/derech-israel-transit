import type { Itinerary, TransferMargin } from '@derech/contracts';

export type TransferMarginTone = 'positive' | 'caution' | 'danger' | 'unknown';

export interface TransferMarginCopy {
  title: string;
  detail: string;
  tone: TransferMarginTone;
}

export function routeTransferMargin(itinerary: Itinerary): TransferMargin | undefined {
  return itinerary.transferMargins?.reduce<TransferMargin | undefined>(
    (minimum, margin) => !minimum || margin.slackMinutes < minimum.slackMinutes
      ? margin
      : minimum,
    undefined,
  );
}

export function activeTransferMargin(
  itinerary: Itinerary,
  currentStep: number,
): TransferMargin | undefined {
  return itinerary.transferMargins
    ?.map((margin) => ({
      margin,
      fromIndex: itinerary.legs.findIndex((leg) => leg.id === margin.fromLegId),
      toIndex: itinerary.legs.findIndex((leg) => leg.id === margin.toLegId),
    }))
    .filter(({ fromIndex, toIndex }) => fromIndex >= 0 && toIndex > currentStep)
    .sort((left, right) => left.toIndex - right.toIndex)[0]?.margin;
}

export function transferMarginCopy(
  itinerary: Itinerary,
  margin?: TransferMargin,
): TransferMarginCopy | undefined {
  if (!itinerary.transfers) return undefined;
  if (!margin || itinerary.transferRisk === 'unknown') {
    return {
      title: 'זמן ההחלפה לא אומת',
      detail: 'המסלול כולל החלפה, אבל אין מספיק נתונים כדי לחשב לה מרווח בטיחות.',
      tone: 'unknown',
    };
  }
  const title = margin.risk === 'low'
    ? 'מרווח החלפה נוח'
    : margin.risk === 'medium'
      ? 'מרווח החלפה מוגבל'
      : 'מרווח החלפה קצר';
  return {
    title,
    detail: `${slackLabel(margin.slackMinutes)} מעבר לזמן ההליכה ולמרווח ביטחון של ${minutesLabel(margin.safetyBufferMinutes)}.`,
    tone: margin.risk === 'low' ? 'positive' : margin.risk === 'medium' ? 'caution' : 'danger',
  };
}

function slackLabel(minutes: number) {
  if (minutes === 0) return 'אין זמן נוסף';
  return `נשאר${minutes === 1 ? 'ת' : 'ות'} ${minutesLabel(minutes)}`;
}

function minutesLabel(minutes: number) {
  return minutes === 1 ? 'דקה אחת' : `${minutes} דקות`;
}
