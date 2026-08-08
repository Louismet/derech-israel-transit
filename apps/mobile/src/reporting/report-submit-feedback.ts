import type { PassengerLocationFailureReason } from '@/location/passenger-location';

export interface ReportFeedback {
  title: string;
  detail: string;
  tone: 'error' | 'warning' | 'success';
  action?: 'open_settings';
  locksSubmission?: boolean;
}

export function locationFailureFeedback(reason: PassengerLocationFailureReason): ReportFeedback {
  if (reason === 'permission_blocked') {
    return {
      title: 'הרשאת המיקום חסומה',
      detail: 'פתחו את הגדרות המכשיר ואפשרו מיקום בזמן השימוש. לאחר החזרה תוכלו לנסות שוב.',
      tone: 'warning',
      action: 'open_settings',
    };
  }
  if (reason === 'permission_denied') {
    return {
      title: 'נדרשת הרשאת מיקום',
      detail: 'לחצו שוב על שליחת הדיווח ואשרו מיקום בזמן השימוש. המיקום המדויק לא יישמר.',
      tone: 'warning',
    };
  }
  return {
    title: 'לא התקבל מיקום מדויק',
    detail: 'עברו למקום עם קליטת GPS טובה ונסו שוב. לא נשלח דיווח ללא בדיקת קרבה.',
    tone: 'error',
  };
}

export function inaccurateLocationFeedback(accuracyMeters: number): ReportFeedback {
  return {
    title: 'דיוק המיקום אינו מספיק',
    detail: `הדיוק שהתקבל הוא כ־${Math.round(accuracyMeters)} מטר. נדרש דיוק של 100 מטר או פחות; המתינו לרגע ונסו שוב.`,
    tone: 'warning',
  };
}

export function distantLocationFeedback(distanceMeters: number): ReportFeedback {
  return {
    title: 'התחנה רחוקה מדי',
    detail: `נמדד מרחק של כ־${Math.round(distanceMeters)} מטר מהתחנה. אפשר לדווח רק בטווח של 250 מטר.`,
    tone: 'warning',
  };
}

export function outsideReportWindowFeedback(nonArrival: boolean): ReportFeedback {
  return {
    title: 'הדיווח אינו זמין בזמן הזה',
    detail: nonArrival
      ? 'דיווח “לא הגיע” זמין רק 5 עד 20 דקות אחרי הזמן המתוכנן.'
      : 'הדיווח הזה זמין מעשר דקות לפני ועד 15 דקות אחרי הזמן המתוכנן.',
    tone: 'warning',
  };
}

export function offlineReportFeedback(): ReportFeedback {
  return {
    title: 'אין חיבור לרשת',
    detail: 'דיווח נשלח רק בזמן אמת כדי לאמת את הנסיעה, השעה והקרבה לתחנה. הוא לא נשמר לתור מאוחר יותר.',
    tone: 'warning',
  };
}

export function reportApiErrorFeedback(error: unknown): ReportFeedback {
  const status = apiErrorStatus(error);
  if (status === 409) {
    return {
      title: 'כבר התקבל דיווח מהמכשיר הזה',
      detail: 'לא נשלח דיווח נוסף לאותה נסיעה. הדיווח הראשון נשאר בתוקף ויכול להתחזק מאישורים עצמאיים.',
      tone: 'success',
      locksSubmission: true,
    };
  }
  if (status === 429) {
    return {
      title: 'נשלחו יותר מדי דיווחים בזמן קצר',
      detail: 'המתינו דקה לפני ניסיון נוסף. ההגבלה מגינה על אמינות הדיווחים.',
      tone: 'warning',
    };
  }
  if (status === 403) {
    return {
      title: 'לא ניתן לאמת את גרסת האפליקציה',
      detail: 'ודאו שהאפליקציה הותקנה מהחנות ושהחיבור פעיל, ואז נסו שוב.',
      tone: 'error',
    };
  }
  return {
    title: 'הדיווח לא נשלח',
    detail: error instanceof Error ? error.message : 'אירעה תקלה זמנית. נסו שוב.',
    tone: 'error',
  };
}

function apiErrorStatus(error: unknown) {
  if (!error || typeof error !== 'object' || !('status' in error)) return undefined;
  return typeof error.status === 'number' ? error.status : undefined;
}
