import type { Arrival, JourneyAlertReceipt } from '@derech/contracts';
import Constants from 'expo-constants';
import * as Device from 'expo-device';
import { Platform } from 'react-native';

import { api } from '@/api/client';
import {
  journeyPointNotificationUrl,
  NOTIFICATION_KIND,
} from '@/notifications/notification-deep-links';
import { prepareNotificationPermission } from '@/notifications/notification-permission';

const CHANNEL_ID = 'journey-alerts';

export interface JourneyAlertResult {
  accepted: boolean;
  message: string;
  receipt?: JourneyAlertReceipt;
}

export async function createJourneyAlert(arrival: Arrival): Promise<JourneyAlertResult> {
  if (Platform.OS === 'web') {
    return { accepted: false, message: 'התראות זמינות באפליקציה המותקנת בטלפון' };
  }
  const Notifications = await import('expo-notifications');
  const granted = await prepareNotificationPermission(Notifications, {
    id: CHANNEL_ID,
    name: 'התראות לנסיעות קרובות',
    importance: 'high',
  }, Platform.OS);
  if (!granted) {
    return { accepted: false, message: 'ההתראות חסומות בהגדרות המכשיר' };
  }
  if (api.localFixtureMode) {
    const scheduled = new Date(arrival.scheduledAt).getTime() - 5 * 60_000;
    const seconds = Math.max(1, Math.round((scheduled - Date.now()) / 1000));
    await Notifications.scheduleNotificationAsync({
      content: {
        title: `דרך · קו ${arrival.line} מתקרב`,
        body: `הגיע הזמן להתכונן לעלייה לכיוון ${arrival.destination}.`,
        data: {
          kind: NOTIFICATION_KIND.journeyPoint,
          journeyPointId: arrival.journeyPointId,
          url: journeyPointNotificationUrl(arrival.journeyPointId),
        },
      },
      trigger: {
        type: Notifications.SchedulableTriggerInputTypes.TIME_INTERVAL,
        seconds,
        channelId: CHANNEL_ID,
      },
    });
    return { accepted: true, message: 'ההתראה נשמרה במכשיר' };
  }
  if (!Device.isDevice) {
    return { accepted: false, message: 'קבלת Push דורשת מכשיר פיזי' };
  }
  const projectId = Constants.easConfig?.projectId
    ?? (Constants.expoConfig?.extra?.eas as { projectId?: string } | undefined)?.projectId;
  if (!projectId) {
    return { accepted: false, message: 'פרויקט ההתראות טרם חובר לבניית EAS' };
  }
  const token = await Notifications.getExpoPushTokenAsync({ projectId });
  const receipt = await api.createJourneyAlert({
    journeyPointId: arrival.journeyPointId,
    pushToken: token.data,
    leadMinutes: 5,
  });
  return { accepted: receipt.accepted, message: receipt.message, receipt };
}
