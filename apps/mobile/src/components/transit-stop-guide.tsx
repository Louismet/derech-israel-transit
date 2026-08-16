import type { NavigationLeg } from '@derech/contracts';
import { useState } from 'react';
import { Pressable, View } from 'react-native';

import {
  transitStopCountLabel,
  transitStopDisplayItems,
  transitStopSequence,
} from '@/navigation/transit-stop-sequence';
import { Text } from '@/components/text';
import { colors } from '@/theme/colors';
import { fonts } from '@/theme/type';

export function TransitStopGuide({ leg }: { leg: NavigationLeg }) {
  const [expanded, setExpanded] = useState(false);
  const sequence = transitStopSequence(leg);
  if (!sequence) return null;

  const items = transitStopDisplayItems(sequence, expanded);
  return (
    <View style={{ backgroundColor: colors.elevated, borderRadius: 18, borderCurve: 'continuous', padding: 15, gap: 11 }}>
      <View style={{ gap: 3 }}>
        <Text selectable style={{ color: colors.primary, fontSize: 12, fontFamily: fonts.black, textAlign: 'right' }}>
          תחנות לפי המסלול המתוכנן
        </Text>
        <Text selectable style={{ color: colors.label, fontSize: 19, fontFamily: fonts.black, textAlign: 'right' }}>
          {transitStopCountLabel(sequence.stopCount)}
        </Text>
      </View>
      <View style={{ gap: 0 }}>
        {items.map((item, displayIndex) => {
          if (item.kind === 'omitted') {
            return (
              <Text key="omitted" selectable style={{ color: colors.secondaryLabel, paddingVertical: 8, textAlign: 'center' }}>
                ועוד {item.count} תחנות
              </Text>
            );
          }
          const boarding = item.index === 0;
          const alighting = item.index === sequence.stops.length - 1;
          const markerColor = alighting ? colors.primary : boarding ? colors.blue : colors.separator;
          const role = boarding ? 'עלייה' : alighting ? 'ירידה' : `תחנה ${item.index}`;
          return (
            <View
              key={`${item.stop.id ?? item.stop.name}-${item.index}`}
              accessibilityLabel={`${role}: ${item.stop.name}${item.stop.platform ? `, רציף ${item.stop.platform}` : ''}`}
              style={{ flexDirection: 'row-reverse', gap: 10, minHeight: 42 }}>
              <View style={{ width: 18, alignItems: 'center' }}>
                <View style={{ width: 11, height: 11, borderRadius: 99, backgroundColor: markerColor, marginTop: 5 }} />
                {displayIndex < items.length - 1 ? (
                  <View style={{ width: 2, flex: 1, minHeight: 20, backgroundColor: colors.separator }} />
                ) : null}
              </View>
              <View style={{ flex: 1, paddingBottom: 8 }}>
                <Text selectable style={{ color: colors.label, fontFamily: alighting ? fonts.bold : fonts.regular, textAlign: 'right' }}>
                  {item.stop.name}{item.stop.platform ? ` · רציף ${item.stop.platform}` : ''}
                </Text>
                <Text selectable style={{ color: alighting ? colors.primary : colors.secondaryLabel, fontSize: 11, fontFamily: fonts.bold, textAlign: 'right' }}>
                  {role}
                </Text>
              </View>
            </View>
          );
        })}
      </View>
      {sequence.stops.length > 6 ? (
        <Pressable
          accessibilityRole="button"
          onPress={() => setExpanded((value) => !value)}
          style={({ pressed }) => ({ alignSelf: 'flex-end', paddingVertical: 7, opacity: pressed ? 0.65 : 1 })}>
          <Text style={{ color: colors.primary, fontFamily: fonts.black, textAlign: 'right' }}>
            {expanded ? 'צמצום רשימת התחנות' : `הצגת כל ${sequence.stops.length} התחנות`}
          </Text>
        </Pressable>
      ) : null}
      <Text selectable style={{ color: colors.secondaryLabel, fontSize: 11, lineHeight: 17, textAlign: 'right' }}>
        זהו רצף התחנות המתוכנן, לא מיקום הרכב בזמן אמת.
      </Text>
    </View>
  );
}
