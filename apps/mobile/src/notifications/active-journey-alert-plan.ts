import type { Itinerary, NavigationLeg } from '@derech/contracts';

export interface JourneyAlertMoment {
  key: string;
  at: Date;
  title: string;
  body: string;
}

export function buildJourneyAlertMoments(itinerary: Itinerary, now = new Date()) {
  const moments: JourneyAlertMoment[] = [];
  itinerary.legs.forEach((leg, index) => {
    const departure = new Date(leg.departureAt);
    const arrival = new Date(leg.arrivalAt);
    if (index === 0 && leg.mode === 'walk') {
      addFutureMoment(moments, now, {
        key: `${leg.id}:leave`,
        at: departure,
        title: 'דרך · הגיע הזמן לצאת',
        body: leg.instruction,
      });
    }
    if (leg.mode !== 'walk' && index === 0) {
      addFutureMoment(moments, now, {
        key: `${leg.id}:board`,
        at: new Date(departure.getTime() - 5 * 60_000),
        title: `דרך · ${modeLabel(leg)} יוצא בקרוב`,
        body: `התכוננו לעלייה ב${leg.from}. בדקו שוב את העדות החיה באפליקציה.`,
      });
    }
    const nextLeg = itinerary.legs[index + 1];
    if (nextLeg) {
      addFutureMoment(moments, now, {
        key: `${leg.id}:transfer`,
        at: new Date(arrival.getTime() - 3 * 60_000),
        title: 'דרך · מתקרבים להחלפה',
        body: `השלב הבא: ${nextLeg.instruction}`,
      });
    } else {
      addFutureMoment(moments, now, {
        key: `${leg.id}:arrive`,
        at: arrival,
        title: 'דרך · הגעתם ליעד',
        body: `הנסיעה ל${leg.to} הסתיימה לפי המסלול המתוכנן.`,
      });
    }
  });
  return moments.sort((left, right) => left.at.getTime() - right.at.getTime());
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
