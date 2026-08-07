import type { ItineraryPreference } from '@derech/contracts';

export const routePreferenceOptions: {
  value: ItineraryPreference;
  label: string;
}[] = [
  { value: 'recommended', label: 'מומלץ' },
  { value: 'fastest', label: 'הכי מהיר' },
  { value: 'fewest_transfers', label: 'פחות החלפות' },
  { value: 'least_walking', label: 'פחות הליכה' },
  { value: 'accessible', label: 'נגיש' },
];

export const routePreferenceLabels = Object.fromEntries(
  routePreferenceOptions.map((item) => [item.value, item.label]),
) as Record<ItineraryPreference, string>;

export function validRoutePreference(value?: string): ItineraryPreference {
  return routePreferenceOptions.some((item) => item.value === value)
    ? value as ItineraryPreference
    : 'recommended';
}
