import type { Href } from 'expo-router';

interface MainTabDefinition {
  name: '(home)' | '(nearby)' | '(report)' | '(reliability)';
  href: Href;
  label: string;
  accessibilityLabel: string;
}

export const mainTabCopy = {
  home: {
    name: '(home)',
    href: '/(tabs)/(home)',
    label: 'מסלול',
    accessibilityLabel: 'מעבר למסך תכנון מסלול',
  },
  nearby: {
    name: '(nearby)',
    href: '/(tabs)/(nearby)',
    label: 'בסביבה',
    accessibilityLabel: 'מעבר לתחבורה בסביבה',
  },
  report: {
    name: '(report)',
    href: '/(tabs)/(report)',
    label: 'דיווח',
    accessibilityLabel: 'מעבר לדיווח נוסעים',
  },
  reliability: {
    name: '(reliability)',
    href: '/(tabs)/(reliability)',
    label: 'אמינות',
    accessibilityLabel: 'מעבר למדדי אמינות',
  },
} as const satisfies Record<string, MainTabDefinition>;

export const mainTabs = Object.values(mainTabCopy);

export function selectedMainTabName(segments: readonly string[]) {
  return mainTabs.find((tab) => segments.includes(tab.name))?.name ?? mainTabCopy.home.name;
}
