import { SymbolView } from 'expo-symbols';
import { useWindowDimensions, type ColorValue } from 'react-native';

import { colors } from '@/theme/colors';

/**
 * SF Symbols on iOS, Material Symbols everywhere else — `expo-symbols` ships both,
 * so icons stay native per platform without another dependency.
 * RTL note: forward motion points left, so `forward` maps to a left chevron.
 */
const symbols = {
  forward: { ios: 'chevron.left', android: 'chevron_left', web: 'chevron_left' },
  search: { ios: 'magnifyingglass', android: 'search', web: 'search' },
  destination: { ios: 'mappin.circle.fill', android: 'place', web: 'place' },
  locate: { ios: 'location.fill', android: 'my_location', web: 'my_location' },
  swap: { ios: 'arrow.up.arrow.down', android: 'swap_vert', web: 'swap_vert' },
  alerts: { ios: 'exclamationmark.bubble.fill', android: 'campaign', web: 'campaign' },
  saved: { ios: 'bookmark.fill', android: 'bookmark', web: 'bookmark' },
  clock: { ios: 'clock.fill', android: 'schedule', web: 'schedule' },
  live: { ios: 'dot.radiowaves.up.forward', android: 'sensors', web: 'sensors' },
  settings: { ios: 'gearshape.fill', android: 'settings', web: 'settings' },
  remove: { ios: 'xmark', android: 'close', web: 'close' },
  expand: { ios: 'chevron.down', android: 'expand_more', web: 'expand_more' },
  collapse: { ios: 'chevron.up', android: 'expand_less', web: 'expand_less' },
  nearby: { ios: 'location.circle.fill', android: 'near_me', web: 'near_me' },
  route: { ios: 'map.fill', android: 'map', web: 'map' },
  report: { ios: 'checkmark.bubble.fill', android: 'rate_review', web: 'rate_review' },
  reliability: { ios: 'chart.bar.fill', android: 'monitoring', web: 'monitoring' },
} as const;

export type IconName = keyof typeof symbols;

/** Icons sit beside text, so they follow Dynamic Type. Capped so they stay glyphs, not blocks. */
const MAXIMUM_ICON_SCALE = 1.6;

export function Icon({
  name,
  size = 18,
  color = colors.secondaryLabel,
}: {
  name: IconName;
  size?: number;
  color?: ColorValue;
}) {
  const { fontScale } = useWindowDimensions();
  const scaled = Math.round(size * Math.min(fontScale || 1, MAXIMUM_ICON_SCALE));
  return <SymbolView name={symbols[name]} size={scaled} tintColor={color} fallback={null} />;
}
