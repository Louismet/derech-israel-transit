import type { Itinerary, NavigationLeg, TransferMargin } from '@derech/contracts';

const FIRST_BOARD_LEAD_MINUTES = 5;
const TRANSFER_BOARD_LEAD_MINUTES = 2;
const GET_READY_LEAD_MINUTES = 3;
const MINIMUM_RIDE_BEFORE_GET_READY_MINUTES = 2;

export interface JourneyAlertMoment {
  key: string;
  at: Date;
  title: string;
  body: string;
}

interface TransferConnection {
  fromIndex: number;
  toIndex: number;
  margin: TransferMargin;
}

export function buildJourneyAlertMoments(itinerary: Itinerary, now = new Date()) {
  const moments: JourneyAlertMoment[] = [];
  const firstLeg = itinerary.legs[0];
  const lastLeg = itinerary.legs.at(-1);
  const transitIndexes = itinerary.legs
    .map((leg, index) => ({ leg, index }))
    .filter(({ leg }) => leg.mode !== 'walk')
    .map(({ index }) => index);
  const firstTransitIndex = transitIndexes[0];
  const lastTransitIndex = transitIndexes.at(-1);
  const connections = verifiedTransferConnections(itinerary);

  if (firstLeg?.mode === 'walk') {
    addFutureMoment(moments, now, {
      key: `${firstLeg.id}:leave`,
      at: new Date(firstLeg.departureAt),
      title: 'דרך · הגיע הזמן לצאת',
      body: firstLeg.instruction,
    });
  }

  if (firstTransitIndex !== undefined) {
    addBoardMoment(
      moments,
      now,
      itinerary.legs[firstTransitIndex],
      FIRST_BOARD_LEAD_MINUTES,
    );
  }

  const getReadyLegIds = new Set<string>();
  for (const connection of connections) {
    const fromLeg = itinerary.legs[connection.fromIndex];
    const toLeg = itinerary.legs[connection.toIndex];
    addGetReadyMoment(moments, now, fromLeg, getReadyLegIds);
    addFutureMoment(moments, now, {
      key: `${fromLeg.id}:transfer`,
      at: new Date(fromLeg.arrivalAt),
      title: 'דרך · רדו והתחילו בהחלפה',
      body: transferInstruction(itinerary, connection),
    });
    addBoardMoment(moments, now, toLeg, TRANSFER_BOARD_LEAD_MINUTES);
  }

  if (lastTransitIndex !== undefined) {
    const lastTransit = itinerary.legs[lastTransitIndex];
    addGetReadyMoment(moments, now, lastTransit, getReadyLegIds);
    if (lastTransitIndex < itinerary.legs.length - 1) {
      const nextLeg = itinerary.legs[lastTransitIndex + 1];
      addFutureMoment(moments, now, {
        key: `${lastTransit.id}:get-off`,
        at: new Date(lastTransit.arrivalAt),
        title: `דרך · רדו ב${lastTransit.to}`,
        body: nextLeg.instruction,
      });
    }
  }

  if (lastLeg) {
    addFutureMoment(moments, now, {
      key: `${lastLeg.id}:arrive`,
      at: new Date(lastLeg.arrivalAt),
      title: 'דרך · הגעתם ליעד',
      body: `ההגעה ל${lastLeg.to} היא לפי זמן המסלול המתוכנן.`,
    });
  }

  return moments.sort((left, right) => left.at.getTime() - right.at.getTime());
}

function verifiedTransferConnections(itinerary: Itinerary): TransferConnection[] {
  if (
    itinerary.transfers <= 0
    || itinerary.transferMargins?.length !== itinerary.transfers
  ) {
    return [];
  }
  const connections = itinerary.transferMargins.flatMap((margin) => {
    const fromIndex = itinerary.legs.findIndex((leg) => leg.id === margin.fromLegId);
    const toIndex = itinerary.legs.findIndex((leg) => leg.id === margin.toLegId);
    if (
      fromIndex < 0
      || toIndex <= fromIndex
      || itinerary.legs[fromIndex].mode === 'walk'
      || itinerary.legs[toIndex].mode === 'walk'
    ) {
      return [];
    }
    return [{ fromIndex, toIndex, margin }];
  }).sort((left, right) => left.fromIndex - right.fromIndex);
  const ordered = connections.every((connection, index) => (
    index === 0 || connections[index - 1].toIndex <= connection.fromIndex
  ));
  return connections.length === itinerary.transfers
    && ordered
    ? connections
    : [];
}

function addBoardMoment(
  moments: JourneyAlertMoment[],
  now: Date,
  leg: NavigationLeg,
  leadMinutes: number,
) {
  const departure = new Date(leg.departureAt);
  addFutureMoment(moments, now, {
    key: `${leg.id}:board`,
    at: new Date(departure.getTime() - leadMinutes * 60_000),
    title: `דרך · ${modeLabel(leg)} יוצא בקרוב`,
    body: `התכוננו לעלייה ב${leg.from}. בדקו באפליקציה את המידע העדכני לפני העלייה.`,
  });
}

function addGetReadyMoment(
  moments: JourneyAlertMoment[],
  now: Date,
  leg: NavigationLeg,
  scheduledLegIds: Set<string>,
) {
  if (scheduledLegIds.has(leg.id)) return;
  scheduledLegIds.add(leg.id);
  const departure = new Date(leg.departureAt);
  const arrival = new Date(leg.arrivalAt);
  const readyAt = new Date(arrival.getTime() - GET_READY_LEAD_MINUTES * 60_000);
  if (
    Number.isNaN(departure.getTime())
    || Number.isNaN(arrival.getTime())
    || readyAt.getTime() < departure.getTime() + MINIMUM_RIDE_BEFORE_GET_READY_MINUTES * 60_000
  ) {
    return;
  }
  addFutureMoment(moments, now, {
    key: `${leg.id}:get-ready`,
    at: readyAt,
    title: `דרך · מתקרבים ל${leg.to}`,
    body: `התכוננו לרדת ב${leg.to}. התזכורת מבוססת על זמן המסלול המתוכנן.`,
  });
}

function transferInstruction(itinerary: Itinerary, connection: TransferConnection) {
  const fromLeg = itinerary.legs[connection.fromIndex];
  const toLeg = itinerary.legs[connection.toIndex];
  const walkingLeg = itinerary.legs
    .slice(connection.fromIndex + 1, connection.toIndex)
    .find((leg) => leg.mode === 'walk');
  const movement = walkingLeg?.instruction ?? toLeg.instruction;
  return `רדו ב${fromLeg.to}. ${movement} ${slackCopy(connection.margin)}`;
}

function slackCopy(margin: TransferMargin) {
  if (margin.slackMinutes === 0) {
    return 'לפי התכנון אין זמן נוסף מעבר להליכה ולמרווח הביטחון.';
  }
  if (margin.slackMinutes === 1) {
    return 'לפי התכנון נשארת דקה אחת מעבר להליכה ולמרווח הביטחון.';
  }
  return `לפי התכנון נשארות ${margin.slackMinutes} דקות מעבר להליכה ולמרווח הביטחון.`;
}

function addFutureMoment(moments: JourneyAlertMoment[], now: Date, moment: JourneyAlertMoment) {
  if (Number.isNaN(moment.at.getTime()) || moment.at.getTime() <= now.getTime() + 5_000) return;
  moments.push(moment);
}

function modeLabel(leg: NavigationLeg) {
  if (leg.mode === 'rail') return leg.line ? `רכבת ${leg.line}` : 'הרכבת';
  if (leg.mode === 'light_rail') return leg.line ? `רכבת קלה ${leg.line}` : 'הרכבת הקלה';
  return leg.line ? `קו ${leg.line}` : 'האוטובוס';
}
