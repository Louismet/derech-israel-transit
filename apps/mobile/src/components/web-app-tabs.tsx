import { useSegments } from 'expo-router';
import { TabList, TabSlot, Tabs, TabTrigger, type TabTriggerSlotProps } from 'expo-router/ui';
import type { Ref } from 'react';
import { Pressable, StyleSheet, type View } from 'react-native';

import { Icon, type IconName } from '@/components/icon';
import { Text } from '@/components/text';
import { mainTabs, selectedMainTabName } from '@/navigation/main-tabs';
import { colors } from '@/theme/colors';
import { fonts } from '@/theme/type';

interface WebTabButtonProps extends TabTriggerSlotProps {
  label: string;
  accessibilityLabel: string;
  icon: IconName;
  selected: boolean;
  ref?: Ref<View>;
}

function WebTabButton({
  label,
  accessibilityLabel,
  icon,
  selected,
  ref,
  isFocused: _isFocused,
  ...props
}: WebTabButtonProps) {
  return (
    <Pressable
      {...props}
      ref={ref}
      accessibilityLabel={accessibilityLabel}
      accessibilityRole="tab"
      accessibilityState={{ selected }}
      aria-selected={selected}
      style={({ pressed }) => [
        styles.tab,
        selected ? styles.selectedTab : undefined,
        pressed ? styles.pressedTab : undefined,
      ]}
    >
      <Icon name={icon} size={19} color={selected ? colors.primary : colors.secondaryLabel} />
      <Text
        selectable={false}
        style={[styles.label, selected ? styles.selectedLabel : undefined]}
      >
        {label}
      </Text>
    </Pressable>
  );
}

export function WebAppTabs() {
  const selectedTabName = selectedMainTabName(useSegments());

  return (
    <Tabs style={styles.root} options={{ backBehavior: 'history' }}>
      <TabSlot style={styles.slot} />
      <TabList style={styles.tabList}>
        {mainTabs.map((tab) => (
          <TabTrigger key={tab.name} name={tab.name} href={tab.href} asChild>
            <WebTabButton
              label={tab.label}
              accessibilityLabel={tab.accessibilityLabel}
              icon={tab.icon}
              selected={selectedTabName === tab.name}
            />
          </TabTrigger>
        ))}
      </TabList>
    </Tabs>
  );
}

const styles = StyleSheet.create({
  root: {
    flex: 1,
    minHeight: 0,
    backgroundColor: colors.background,
  },
  slot: {
    flex: 1,
  },
  tabList: {
    position: 'absolute',
    top: 16,
    right: 16,
    left: 16,
    zIndex: 100,
    maxWidth: 440,
    minHeight: 56,
    marginHorizontal: 'auto',
    padding: 4,
    gap: 4,
    flexDirection: 'row-reverse',
    alignItems: 'stretch',
    borderWidth: 1,
    borderColor: colors.separator,
    borderRadius: 24,
    backgroundColor: 'rgba(255, 253, 248, 0.96)',
    boxShadow: '0 5px 22px rgba(31, 45, 37, 0.11)',
  },
  tab: {
    flex: 1,
    minWidth: 0,
    minHeight: 48,
    paddingHorizontal: 4,
    paddingVertical: 6,
    borderRadius: 19,
    alignItems: 'center',
    justifyContent: 'center',
    gap: 2,
  },
  selectedTab: {
    backgroundColor: colors.primarySoft,
  },
  pressedTab: {
    opacity: 0.72,
  },
  label: {
    minWidth: 0,
    flexShrink: 1,
    color: colors.secondaryLabel,
    fontSize: 14,
    lineHeight: 20,
    fontFamily: fonts.bold,
    textAlign: 'center',
    writingDirection: 'rtl',
  },
  selectedLabel: {
    color: colors.primary,
    fontFamily: fonts.black,
  },
});
