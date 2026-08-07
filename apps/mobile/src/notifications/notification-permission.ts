type NotificationsApi = Pick<
  typeof import('expo-notifications'),
  'AndroidImportance' | 'requestPermissionsAsync' | 'setNotificationChannelAsync'
>;

export interface NotificationChannelSpec {
  id: string;
  name: string;
  importance: 'default' | 'high';
}

export async function prepareNotificationPermission(
  Notifications: NotificationsApi,
  channel: NotificationChannelSpec,
  platform: string,
) {
  if (platform === 'android') {
    await Notifications.setNotificationChannelAsync(channel.id, {
      name: channel.name,
      importance: channel.importance === 'high'
        ? Notifications.AndroidImportance.HIGH
        : Notifications.AndroidImportance.DEFAULT,
    });
  }
  return (await Notifications.requestPermissionsAsync()).granted;
}
