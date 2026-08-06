import { Color } from 'expo-router';
import { Platform } from 'react-native';

export const colors = {
  background: Platform.select({
    ios: Color.ios.systemGroupedBackground,
    android: Color.android.dynamic.surface,
    default: '#F4F1E9',
  })!,
  surface: Platform.select({
    ios: Color.ios.secondarySystemGroupedBackground,
    android: Color.android.dynamic.surfaceContainer,
    default: '#FFFDF8',
  })!,
  elevated: Platform.select({
    ios: Color.ios.tertiarySystemGroupedBackground,
    android: Color.android.dynamic.surfaceContainerHigh,
    default: '#FFFFFF',
  })!,
  label: Platform.select({
    ios: Color.ios.label,
    android: Color.android.dynamic.onSurface,
    default: '#17211B',
  })!,
  secondaryLabel: Platform.select({
    ios: Color.ios.secondaryLabel,
    android: Color.android.dynamic.onSurfaceVariant,
    default: '#5C675F',
  })!,
  separator: Platform.select({
    ios: Color.ios.separator,
    android: Color.android.dynamic.outlineVariant,
    default: '#D8D5CC',
  })!,
  primary: '#0B6B53',
  primarySoft: '#DDEDE6',
  ink: '#17211B',
  cream: '#F4F1E9',
  amber: '#A35E00',
  amberSoft: '#FFF0CE',
  red: '#B3261E',
  redSoft: '#F9DEDC',
  blue: '#275D9F',
  blueSoft: '#E2ECF8',
  purple: '#6C4FA1',
  purpleSoft: '#EEE6F8',
  muted: '#6F7B73',
  white: '#FFFFFF',
};

export const modeColors = {
  walk: '#65736A',
  bus: '#2878C8',
  rail: '#6941C6',
  light_rail: '#C7372F',
} as const;

