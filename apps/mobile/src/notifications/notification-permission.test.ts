import { describe, expect, it, vi } from 'vitest';

import { prepareNotificationPermission } from './notification-permission';

type NotificationsApi = Parameters<typeof prepareNotificationPermission>[0];

describe('notification permission preparation', () => {
  it('creates the Android channel before asking for permission', async () => {
    const calls: string[] = [];
    const api = {
      AndroidImportance: { HIGH: 4, DEFAULT: 3 },
      setNotificationChannelAsync: vi.fn(async (id, settings) => {
        calls.push(`channel:${id}:${settings.importance}`);
      }),
      requestPermissionsAsync: vi.fn(async () => {
        calls.push('permission');
        return { granted: true };
      }),
    } as unknown as NotificationsApi;

    await expect(prepareNotificationPermission(api, {
      id: 'active-journey',
      name: 'ליווי נסיעה פעילה',
      importance: 'high',
    }, 'android')).resolves.toBe(true);
    expect(calls).toEqual(['channel:active-journey:4', 'permission']);
  });

  it('does not create an Android channel on iPhone', async () => {
    const setChannel = vi.fn();
    const api = {
      AndroidImportance: { HIGH: 4, DEFAULT: 3 },
      setNotificationChannelAsync: setChannel,
      requestPermissionsAsync: vi.fn(async () => ({ granted: false })),
    } as unknown as NotificationsApi;

    await expect(prepareNotificationPermission(api, {
      id: 'saved-journeys',
      name: 'נסיעות קבועות',
      importance: 'default',
    }, 'ios')).resolves.toBe(false);
    expect(setChannel).not.toHaveBeenCalled();
  });
});
