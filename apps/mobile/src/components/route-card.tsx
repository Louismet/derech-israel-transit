import type { Itinerary } from '@derech/contracts';
import { Pressable, View } from 'react-native';

import { EvidenceBadge } from '@/components/evidence-badge';
import { ModeMark } from '@/components/mode-mark';
import { Text } from '@/components/text';
import { TransferMarginNotice } from '@/components/transfer-margin-notice';
import { routePreferenceLabels } from '@/navigation/route-preferences';
import {
  type CurrentArrivalMap,
  routeCurrentEvidenceSummary,
} from '@/navigation/route-current-evidence';
import { colors } from '@/theme/colors';
import { fonts } from '@/theme/type';
import { formatClock, formatTransfers } from '@/utils/format';

export function RouteCard({
  itinerary,
  currentArrivals = {},
  onPress,
}: {
  itinerary: Itinerary;
  currentArrivals?: CurrentArrivalMap;
  onPress: () => void;
}) {
  const highlights = itinerary.highlights?.length ? itinerary.highlights : [itinerary.label];
  const evidence = routeCurrentEvidenceSummary(itinerary, currentArrivals);
  const transferLabel = itinerary.transfers
    ? itinerary.minimumTransferSlackMinutes === undefined
      ? 'זמן ההחלפה לא אומת'
      : `${itinerary.minimumTransferSlackMinutes} דקות נוספות להחלפה`
    : '';
  const communityTone = evidence.communityTone === 'supported'
    ? { color: colors.primary, backgroundColor: colors.primarySoft, label: 'עדות נוסעים נתמכת' }
    : { color: colors.amber, backgroundColor: colors.amberSoft, label: evidence.communityTone === 'disputed' ? 'דיווחי נוסעים סותרים' : 'עדות נוסעים ממתינה' };
  const officialAlertLabel = evidence.exactCancellationLegCount
    ? evidence.exactCancellationLegCount === 1
      ? 'ביטול רשמי תואם בקטע אחד'
      : `ביטול רשמי תואם ב־${evidence.exactCancellationLegCount} קטעים`
    : evidence.officialAlertLegCount === 1
      ? 'הודעת שירות רשמית בקטע אחד'
      : `הודעת שירות רשמית ב־${evidence.officialAlertLegCount} קטעים`;
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`${highlights.map((item) => routePreferenceLabels[item]).join(', ')}, ${itinerary.durationMinutes} דקות, ${formatTransfers(itinerary.transfers)}${transferLabel ? `, ${transferLabel}` : ''}`}
      onPress={onPress}
      style={({ pressed }) => ({
      backgroundColor: colors.surface,
      borderRadius: 22,
      borderCurve: 'continuous',
      padding: 18,
      gap: 14,
      opacity: pressed ? 0.84 : 1,
      boxShadow: '0 3px 18px rgba(31, 45, 37, 0.07)',
      })}
    >
      <View style={{ flexDirection: 'row-reverse', alignItems: 'center', justifyContent: 'space-between', gap: 12 }}>
        <View style={{ gap: 3 }}>
          <View style={{ flexDirection: 'row-reverse', flexWrap: 'wrap', gap: 5 }}>
            {highlights.map((item) => (
              <View key={item} style={{ backgroundColor: colors.primarySoft, borderRadius: 999, paddingHorizontal: 8, paddingVertical: 4 }}>
                <Text style={{ color: colors.primary, fontSize: 11, fontFamily: fonts.black }}>
                  {routePreferenceLabels[item]}
                </Text>
              </View>
            ))}
          </View>
          <Text selectable style={{ color: colors.label, fontSize: 25, fontFamily: fonts.black, textAlign: 'right', fontVariant: ['tabular-nums'] }}>
            {itinerary.durationMinutes} דק׳
          </Text>
        </View>
        <View style={{ alignItems: 'flex-start', gap: 5 }}>
          <Text selectable style={{ color: colors.label, fontSize: 15, fontFamily: fonts.medium }}>
            {formatClock(itinerary.departureAt)}–{formatClock(itinerary.arrivalAt)}
          </Text>
          <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12 }}>
            {itinerary.walkingMinutes} דק׳ הליכה · {formatTransfers(itinerary.transfers)}
          </Text>
        </View>
      </View>

      <View style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 7, flexWrap: 'wrap' }}>
        {itinerary.legs.map((leg) => <ModeMark key={leg.id} mode={leg.mode} line={leg.line} />)}
      </View>

      <Text selectable style={{ color: colors.secondaryLabel, fontSize: 13, lineHeight: 19, textAlign: 'right' }}>
        {itinerary.reason}
      </Text>

      <TransferMarginNotice itinerary={itinerary} />

      {itinerary.accessibilityScore !== undefined ? (
        <Text selectable style={{ color: colors.amber, fontSize: 12, fontFamily: fonts.bold, textAlign: 'right' }}>
          ציון נגישות יחסי {Math.round(itinerary.accessibilityScore * 100)}% · לפי הנתונים הזמינים
        </Text>
      ) : null}

      {evidence.officialAlertLegCount ? (
        <View style={{
          backgroundColor: evidence.exactCancellationLegCount ? colors.redSoft : colors.amberSoft,
          borderColor: evidence.exactCancellationLegCount ? '#E8B4B0' : '#E6C681',
          borderRadius: 13,
          borderWidth: 1,
          gap: 4,
          padding: 10,
        }}>
          <Text selectable style={{
            color: evidence.exactCancellationLegCount ? colors.red : colors.amber,
            fontSize: 12,
            fontFamily: fonts.black,
            lineHeight: 18,
            textAlign: 'right',
          }}>
            {officialAlertLabel}: {evidence.officialAlertLabels.join(' · ')}
          </Text>
          {!evidence.exactCancellationLegCount ? (
            <Text selectable style={{ color: colors.amber, fontSize: 11, fontFamily: fonts.medium, lineHeight: 17, textAlign: 'right' }}>
              הודעה כללית אינה מוכיחה שהנסיעה המסוימת בוטלה
            </Text>
          ) : null}
        </View>
      ) : null}

      {evidence.communityLabels.length ? (
        <View style={{ backgroundColor: communityTone.backgroundColor, borderRadius: 13, padding: 10 }}>
          <Text selectable style={{ color: communityTone.color, fontSize: 12, fontFamily: fonts.bold, lineHeight: 18, textAlign: 'right' }}>
            {communityTone.label}: {evidence.communityLabels.join(' · ')}
          </Text>
        </View>
      ) : null}

      {evidence.riskAdvisoryLegCount ? (
        <Text selectable style={{ color: colors.amber, fontSize: 11, fontFamily: fonts.bold, lineHeight: 17, textAlign: 'right' }}>
          תחזית היסטורית נפרדת ב־{evidence.riskAdvisoryLegCount} קטעים · זו אינה הודעת ביטול
        </Text>
      ) : null}

      <View style={{ flexDirection: 'row-reverse', gap: 8, alignItems: 'center' }}>
        <EvidenceBadge status={evidence.overallStatus} compact />
        {evidence.liveLegCount > 0 && evidence.liveLegCount < evidence.transitLegCount ? (
          <Text selectable style={{ color: colors.secondaryLabel, fontSize: 11, fontFamily: fonts.medium }}>
            {evidence.liveLegCount} מתוך {evidence.transitLegCount} קטעים עם אות חי
          </Text>
        ) : null}
        <Text selectable style={{ color: colors.primary, fontSize: 12, fontFamily: fonts.medium }}>
          {itinerary.reliabilityScore === undefined
            ? 'אמינות: עדיין בלמידה'
            : `אמינות ${itinerary.reliabilityScore}%`}
        </Text>
      </View>
    </Pressable>
  );
}
