import type { SavedJourney } from '@derech/contracts';
import { Platform } from 'react-native';

import { weeklyReminderSlots } from '@/saved/journey-schedule';
import {
  savedJourneyReminderContent,
  validSavedJourneyNotificationReference,
} from '@/notifications/notification-deep-links';

const CHANNEL_ID = 'saved-journeys';

export interface SavedJourneyReminderResult {
  accepted: boolean;
  message: string;
  notificationIds: string[];
}

export async function scheduleSavedJourneyReminders(
  journey: SavedJourney,
  previousNotificationIds: string[] = [],
): Promise<SavedJourneyReminderResult> {
  if (!validSavedJourneyNotificationReference(journey.notificationReference)) {
    return {
      accepted: false,
      message: 'הנסיעה נשמרה, אך לא ניתן היה ליצור הפניה פרטית לתזכורת',
      notificationIds: [],
    };
  }
  if (journey.arriveBy) {
    return {
      accepted: false,
      message: 'הנסיעה נשמרה; זמן היציאה יחושב מחדש בכל פתיחה ולכן לא נקבעה תזכורת קבועה',
      notificationIds: [],
    };
  }
  if (Platform.OS === 'web') {
    return {
      accepted: false,
      message: 'הנסיעה נשמרה; תזכורות שבועיות זמינות באפליקציה המותקנת בטלפון',
      notificationIds: [],
    };
  }
  const Notifications = await import('expo-notifications');
  const permission = await Notifications.requestPermissionsAsync();
  if (!permission.granted) {
    return {
      accepted: false,
      message: 'הנסיעה נשמרה, אך ההתראות חסומות בהגדרות המכשיר',
      notificationIds: [],
    };
  }
  if (Platform.OS === 'android') {
    await Notifications.setNotificationChannelAsync(CHANNEL_ID, {
      name: 'תזכורות לנסיעות קבועות',
      importance: Notifications.AndroidImportance.DEFAULT,
    });
  }
  const slots = weeklyReminderSlots(journey.weekdays, journey.departureTime);
  const created: string[] = [];
  try {
    for (const slot of slots) {
      created.push(await Notifications.scheduleNotificationAsync({
        content: savedJourneyReminderContent(journey.notificationReference),
        trigger: {
          type: Notifications.SchedulableTriggerInputTypes.WEEKLY,
          weekday: slot.weekday + 1,
          hour: slot.hour,
          minute: slot.minute,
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
    message: 'הנסיעה נשמרה עם תזכורת 15 דקות לפני היציאה',
    notificationIds: created,
  };
}

export async function cancelSavedJourneyReminders(notificationIds: string[] = []) {
  if (Platform.OS === 'web' || !notificationIds.length) return;
  const Notifications = await import('expo-notifications');
  await Promise.all(notificationIds.map((id) => Notifications.cancelScheduledNotificationAsync(id)));
}
