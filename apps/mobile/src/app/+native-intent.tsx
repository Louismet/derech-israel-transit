import { safeIncomingAppPath } from '@/notifications/notification-deep-links';

export function redirectSystemPath({ path }: { path: string; initial: boolean }) {
  return safeIncomingAppPath(path);
}
