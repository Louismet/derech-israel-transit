import { NativeTabs } from 'expo-router/unstable-native-tabs';

import { colors } from '@/theme/colors';

export default function TabsLayout() {
  return (
    <NativeTabs backgroundColor={colors.surface} indicatorColor={colors.primarySoft}>
      <NativeTabs.Trigger name="(home)">
        <NativeTabs.Trigger.Icon sf="map.fill" md="map" />
        <NativeTabs.Trigger.Label>מסלול</NativeTabs.Trigger.Label>
      </NativeTabs.Trigger>
      <NativeTabs.Trigger name="(nearby)">
        <NativeTabs.Trigger.Icon sf="location.fill" md="near_me" />
        <NativeTabs.Trigger.Label>בסביבה</NativeTabs.Trigger.Label>
      </NativeTabs.Trigger>
      <NativeTabs.Trigger name="(report)">
        <NativeTabs.Trigger.Icon sf="checkmark.bubble.fill" md="campaign" />
        <NativeTabs.Trigger.Label>דיווח</NativeTabs.Trigger.Label>
      </NativeTabs.Trigger>
      <NativeTabs.Trigger name="(reliability)">
        <NativeTabs.Trigger.Icon sf="chart.bar.fill" md="monitoring" />
        <NativeTabs.Trigger.Label>אמינות</NativeTabs.Trigger.Label>
      </NativeTabs.Trigger>
    </NativeTabs>
  );
}

