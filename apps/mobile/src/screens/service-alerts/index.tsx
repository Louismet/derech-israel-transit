import type { ServiceAlertBulletin, ServiceAlertsResponse } from '@derech/contracts';
import { useMemo, useState } from 'react';
import { Linking, Pressable, RefreshControl, ScrollView, TextInput, View } from 'react-native';

import { useRuntimeDataEnvironment } from '@/api/data-environment';
import { ModeMark } from '@/components/mode-mark';
import { ErrorState, LoadingState } from '@/components/screen-state';
import { SectionCard } from '@/components/section-card';
import { Text } from '@/components/text';
import { useOnlineStatus } from '@/hooks/use-connectivity';
import { useServiceAlerts } from '@/hooks/use-transit-data';
import {
  filterServiceAlertBulletins,
  formatServiceAlertWindow,
  isFreshServiceAlertResponse,
  serviceAlertKindLabel,
  serviceAlertModeFilters,
  serviceAlertScopeLabel,
  type ServiceAlertModeFilter,
} from '@/service-alerts/bulletins';
import { colors } from '@/theme/colors';
import { fonts } from '@/theme/type';
import { formatClock } from '@/utils/format';

export function ServiceAlertsScreen() {
  const dataEnvironment = useRuntimeDataEnvironment();
  const online = useOnlineStatus();
  const query = useServiceAlerts(online);
  const [mode, setMode] = useState<ServiceAlertModeFilter>('all');
  const [search, setSearch] = useState('');
  const alerts = useMemo(
    () => filterServiceAlertBulletins(query.data?.alerts ?? [], mode, search),
    [mode, query.data?.alerts, search],
  );
  const canReadCurrentData = online || dataEnvironment === 'local_demo';
  const responseIsFresh = isFreshServiceAlertResponse(query.dataUpdatedAt);
  const canShowResponse = canReadCurrentData && !query.error && responseIsFresh;

  return (
    <ScrollView
      contentInsetAdjustmentBehavior="automatic"
      keyboardShouldPersistTaps="handled"
      refreshControl={(
        <RefreshControl
          refreshing={query.isRefetching}
          enabled={canReadCurrentData}
          onRefresh={() => void query.refetch()}
          tintColor={colors.primary}
        />
      )}
      contentContainerStyle={{ padding: 18, paddingBottom: 40, gap: 16 }}
    >
      <View style={{ gap: 6 }}>
        <Text selectable style={{ color: colors.primary, fontSize: 13, fontFamily: fonts.black, textAlign: 'right' }}>
          תמונת מצב רשמית
        </Text>
        <Text selectable style={{ color: colors.label, fontSize: 28, lineHeight: 34, fontFamily: fonts.black, textAlign: 'right' }}>
          שיבושים ושינויים עכשיו
        </Text>
        <Text selectable style={{ color: colors.secondaryLabel, lineHeight: 21, textAlign: 'right' }}>
          הודעות משרד התחבורה לכל הארץ, בלי לערבב ביניהן לבין תחזיות או דיווחי נוסעים.
        </Text>
      </View>

      {!canReadCurrentData ? (
        <SectionCard title="אין חיבור לאימות ההודעות" eyebrow="מידע רשמי אינו נשמר אופליין">
          <Text selectable style={{ color: colors.secondaryLabel, lineHeight: 21, textAlign: 'right' }}>
            הודעה יכולה להתבטל בחבילה הרשמית הבאה. לכן לא נציג עותק ישן כאילו הוא עדיין פעיל.
          </Text>
        </SectionCard>
      ) : null}

      {query.isLoading || (query.data && !responseIsFresh && !query.error) ? (
        <LoadingState label="מאמתים את חבילת ההודעות העדכנית…" />
      ) : null}
      {canReadCurrentData && query.error ? (
        <ErrorState message={query.error.message} retry={() => void query.refetch()} />
      ) : null}

      {query.data && canShowResponse ? <FeedStatusCard response={query.data} /> : null}

      {query.data?.status === 'current' && canShowResponse ? (
        <>
          <SectionCard title="סינון ההודעות" eyebrow={`${query.data.totalActive} הודעות פעילות בחבילה`}>
            <View accessibilityRole="tablist" style={{ flexDirection: 'row-reverse', flexWrap: 'wrap', gap: 8 }}>
              {serviceAlertModeFilters.map((option) => {
                const selected = mode === option.id;
                return (
                  <Pressable
                    key={option.id}
                    accessibilityRole="tab"
                    accessibilityState={{ selected }}
                    onPress={() => setMode(option.id)}
                    style={{
                      minHeight: 42,
                      justifyContent: 'center',
                      borderRadius: 15,
                      borderCurve: 'continuous',
                      paddingHorizontal: 13,
                      backgroundColor: selected ? colors.primary : colors.primarySoft,
                    }}
                  >
                    <Text style={{ color: selected ? colors.white : colors.primary, fontFamily: fonts.bold }}>
                      {option.label}
                    </Text>
                  </Pressable>
                );
              })}
            </View>
            <TextInput
              accessibilityLabel="חיפוש בהודעות השירות"
              value={search}
              onChangeText={setSearch}
              placeholder="חיפוש קו, מפעיל או מקום"
              placeholderTextColor={colors.secondaryLabel}
              returnKeyType="search"
              style={{
                minHeight: 50,
                borderWidth: 1,
                borderColor: colors.separator,
                borderRadius: 16,
                borderCurve: 'continuous',
                paddingHorizontal: 14,
                color: colors.label,
                backgroundColor: colors.elevated,
                textAlign: 'right',
                writingDirection: 'rtl',
              }}
            />
          </SectionCard>

          {alerts.length ? alerts.map((alert) => (
            <ServiceAlertCard key={alert.id} alert={alert} />
          )) : (
            <SectionCard title={query.data.totalActive ? 'אין התאמה לסינון' : 'לא פורסמו הודעות פעילות בחבילה האחרונה'}>
              <Text selectable style={{ color: colors.secondaryLabel, lineHeight: 21, textAlign: 'right' }}>
                {query.data.totalActive
                  ? 'אפשר לבחור אמצעי תחבורה אחר או לנקות את החיפוש.'
                  : 'זה אינו מבטיח שכל השירות פועל כרגיל; זמני אמת ודיווחי נוסעים נבדקים בנפרד.'}
              </Text>
            </SectionCard>
          )}

          {query.data.truncated ? (
            <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, lineHeight: 18, textAlign: 'right' }}>
              מוצגות 100 ההודעות הדחופות ביותר. הודעות נוספות קיימות בחבילה הרשמית.
            </Text>
          ) : null}
        </>
      ) : null}
    </ScrollView>
  );
}

function FeedStatusCard({ response }: { response: ServiceAlertsResponse }) {
  if (response.environment === 'demo') {
    return (
      <SectionCard title="מצב הדגמה בלבד" eyebrow="לא מידע רשמי פעיל">
        <Text selectable style={{ color: colors.amber, fontFamily: fonts.bold, lineHeight: 21, textAlign: 'right' }}>
          ההודעות במסך הזה נועדו לבדיקת הממשק. הן אינן מתארות שיבוש אמיתי.
        </Text>
      </SectionCard>
    );
  }
  if (response.status === 'unconfigured') {
    return (
      <SectionCard title="המקור הרשמי טרם חובר" eyebrow="אין הסקת שיבוש">
        <Text selectable style={{ color: colors.secondaryLabel, lineHeight: 21, textAlign: 'right' }}>
          עד לחיבור פיד ההודעות של משרד התחבורה, המסך לא יציג הודעות משוערות או מועתקות ממקור אחר.
        </Text>
      </SectionCard>
    );
  }
  if (response.status === 'unavailable') {
    return (
      <SectionCard title="אי אפשר לאמת כרגע את ההודעות" eyebrow="המקור הרשמי אינו עדכני">
        <Text selectable style={{ color: colors.red, lineHeight: 21, textAlign: 'right' }}>
          הסתרנו את החבילה הקודמת. תקלה במקור אינה הוכחה לביטול או לשינוי בשירות.
        </Text>
      </SectionCard>
    );
  }
  return (
    <SectionCard title="החבילה הרשמית עדכנית" eyebrow="מקור נפרד מזמן אמת ודיווחי קהילה">
      <Text selectable style={{ color: colors.secondaryLabel, lineHeight: 20, textAlign: 'right' }}>
        {response.feedTimestamp
          ? `עודכנה ב־${formatClock(response.feedTimestamp)} · ${response.sourceLabel}`
          : response.sourceLabel}
      </Text>
    </SectionCard>
  );
}

function ServiceAlertCard({ alert }: { alert: ServiceAlertBulletin }) {
  const dangerous = alert.kind === 'trip_cancelled';
  const tone = dangerous ? colors.red : alert.kind === 'notice' ? colors.blue : colors.amber;
  const softTone = dangerous ? colors.redSoft : alert.kind === 'notice' ? colors.blueSoft : colors.amberSoft;
  return (
    <SectionCard title={alert.title} eyebrow={serviceAlertKindLabel(alert)}>
      <View style={{ height: 5, borderRadius: 99, backgroundColor: tone }} />
      <Text selectable style={{ color: colors.label, fontSize: 15, lineHeight: 23, textAlign: 'right' }}>
        {alert.description}
      </Text>
      <View style={{ alignSelf: 'stretch', backgroundColor: softTone, borderRadius: 15, borderCurve: 'continuous', padding: 12, gap: 4 }}>
        <Text selectable style={{ color: tone, fontFamily: fonts.black, textAlign: 'right' }}>
          {serviceAlertScopeLabel(alert)}
        </Text>
        <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, lineHeight: 18, textAlign: 'right' }}>
          בתוקף {formatServiceAlertWindow(alert.startsAt, alert.endsAt)}
        </Text>
      </View>

      {alert.affectedRoutes.length ? (
        <View style={{ gap: 9 }}>
          <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, fontFamily: fonts.bold, textAlign: 'right' }}>
            קווים שזוהו בהודעה
          </Text>
          {alert.affectedRoutes.slice(0, 6).map((route) => (
            <View key={route.routeId} style={{ flexDirection: 'row-reverse', alignItems: 'center', gap: 10 }}>
              <ModeMark mode={route.mode} line={route.lineLabel} />
              <Text selectable style={{ flex: 1, color: colors.label, fontFamily: fonts.bold, textAlign: 'right' }}>
                {route.operatorName}
              </Text>
            </View>
          ))}
          {alert.affectedRouteCount > alert.affectedRoutes.length ? (
            <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, textAlign: 'right' }}>
              ההודעה כוללת עוד {alert.affectedRouteCount - alert.affectedRoutes.length} קווים; הפרטים המלאים מופיעים בתוכן ההודעה.
            </Text>
          ) : null}
        </View>
      ) : null}

      {alert.exactTripCancellation ? (
        <Text selectable style={{ color: colors.red, fontSize: 12, fontFamily: fonts.bold, lineHeight: 19, textAlign: 'right' }}>
          הפיד כולל ביטול רשמי {alert.exactTripCancellationCount === 1 ? 'לנסיעה מסוימת אחת' : `ל־${alert.exactTripCancellationCount} נסיעות מסוימות`}. אין בכך הוכחה שכל הקו בוטל.
        </Text>
      ) : null}

      {alert.url ? (
        <Pressable
          accessibilityRole="link"
          onPress={() => void Linking.openURL(alert.url!).catch(() => undefined)}
          style={{ alignSelf: 'flex-end', paddingVertical: 5 }}
        >
          <Text style={{ color: colors.primary, fontFamily: fonts.bold, textAlign: 'right' }}>פתיחת המקור הרשמי</Text>
        </Pressable>
      ) : null}
    </SectionCard>
  );
}
