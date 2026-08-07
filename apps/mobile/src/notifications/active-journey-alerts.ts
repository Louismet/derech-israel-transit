import type { Itinerary } from '@derech/contracts';
import { Platform } from 'react-native';

import { buildJourneyAlertMoments } from '@/notifications/active-journey-alert-plan';
import {
  activeJourneyNotificationUrl,
  NOTIFICATION_KIND,
} from '@/notifications/notification-deep-links';

const CHANNEL_ID = 'active-journey';

export interface ActiveJourneyAlertsResult {
  accepted: boolean;
  message: string;
  notificationIds: string[];
}

export async function scheduleActiveJourneyAlerts(
  itinerary: Itinerary,
  previousNotificationIds: string[] = [],
): Promise<ActiveJourneyAlertsResult> {
  if (Platform.OS === 'web') {
    return { accepted: false, message: 'התראות מסע זמינות באפליקציה המותקנת בטלפון', notificationIds: [] };
  }
  const Notifications = await import('expo-notifications');
  const permission = await Notifications.requestPermissionsAsync();
  if (!permission.granted) {
    return { accepted: false, message: 'ההתראות חסומות בהגדרות המכשיר', notificationIds: [] };
  }
  if (Platform.OS === 'android') {
    await Notifications.setNotificationChannelAsync(CHANNEL_ID, {
      name: 'ליווי נסיעה פעילה',
      importance: Notifications.AndroidImportance.HIGH,
    });
  }
  const moments = buildJourneyAlertMoments(itinerary);
  if (!moments.length) {
    return { accepted: false, message: 'אין במסלול הזה זמנים עתידיים שאפשר להזכיר', notificationIds: [] };
  }
  const created: string[] = [];
  try {
    for (const moment of moments) {
      created.push(await Notifications.scheduleNotificationAsync({
        content: {
          title: moment.title,
          body: moment.body,
          data: {
            kind: NOTIFICATION_KIND.activeJourney,
            itineraryId: itinerary.id,
            event: moment.key,
            url: activeJourneyNotificationUrl(itinerary.id),
          },
        },
        trigger: {
          type: Notifications.SchedulableTriggerInputTypes.DATE,
          date: moment.at,
          channelId: CHANNEL_ID,
        },
      }));
    }
  } catch (error) {
    await Promise.all(created.map((id) => Notifications.cancelScheduledNotificationAsync(id)));
    throw error;
  }
  await Promise.all(previousNotificationIds.map((id) => Notifications.cancelScheduledNotificationAsync(id)));
  return {
    accepted: true,
    message: `${created.length} התראות מסע נשמרו במכשיר`,
    notificationIds: created,
  };
}

export async function cancelActiveJourneyAlerts(notificationIds: string[] = []) {
  if (Platform.OS === 'web' || !notificationIds.length) return;
  const Notifications = await import('expo-notifications');
  await Promise.all(notificationIds.map((id) => Notifications.cancelScheduledNotificationAsync(id)));
}
