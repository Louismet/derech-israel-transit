export function formatClock(value: string): string {
  return new Intl.DateTimeFormat('he-IL', {
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).format(new Date(value));
}

export function formatDistance(meters: number): string {
  if (meters < 1000) return `${Math.round(meters)} מ׳`;
  return `${(meters / 1000).toFixed(1)} ק״מ`;
}

export function formatTransfers(count: number): string {
  if (count === 0) return 'ללא החלפות';
  if (count === 1) return 'החלפה אחת';
  return `${count} החלפות`;
}

export function relativeSignalTime(value?: string): string {
  if (!value) return 'לא התקבל אות חי';
  const seconds = Math.max(0, Math.round((Date.now() - new Date(value).getTime()) / 1000));
  if (seconds < 60) return `אות לפני ${seconds} שנ׳`;
  return `אות לפני ${Math.round(seconds / 60)} דק׳`;
}
