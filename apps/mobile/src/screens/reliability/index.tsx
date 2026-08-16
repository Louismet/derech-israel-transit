import type {
  RouteSearchItem,
  SourceCapability,
  TransitDirectionId,
  TransitMode,
} from '@derech/contracts';
import { useLocalSearchParams } from 'expo-router';
import { useEffect, useMemo, useState } from 'react';
import { type ColorValue, Platform, Pressable, ScrollView, TextInput, View } from 'react-native';

import {
  type RuntimeDataEnvironment,
  useRuntimeDataEnvironment,
} from '@/api/data-environment';
import { MetricCard } from '@/components/metric-card';
import { OfflineDataNotice } from '@/components/offline-data-notice';
import { ErrorState, LoadingState } from '@/components/screen-state';
import { SectionCard } from '@/components/section-card';
import { Text } from '@/components/text';
import { reportCopy } from '@/content/he';
import { useOnlineStatus } from '@/hooks/use-connectivity';
import { useFavoriteLines } from '@/hooks/use-favorite-lines';
import {
  useIssuePatterns,
  useNationalIssuePatterns,
  useNearby,
  useOperatorReliability,
  useReliability,
  useRouteSearch,
  useSourceCapabilities,
} from '@/hooks/use-transit-data';
import { usePassengerLocation } from '@/location/passenger-location';
import { selectedDirectionForRoute } from '@/reliability/direction-selection';
import { colors } from '@/theme/colors';
import { fonts } from '@/theme/type';

import {
  describeSourceCapability,
  nearbyRouteOptions,
  type SourceStatusTone,
} from './view-model';
import { AreaAccountability } from './area-accountability';
import { DelayDistributionSection } from './delay-distribution-section';
import { DirectionReliabilityFilter } from './direction-reliability-filter';
import { OperatorReliabilitySection } from './operator-reliability-section';
import { WeekdayReliabilitySection } from './weekday-reliability-section';

export function ReliabilityScreen() {
  const dataEnvironment = useRuntimeDataEnvironment();
  const fixtureMode = dataEnvironment !== 'official';
  const params = useLocalSearchParams<{ routeId?: string }>();
  const [selection, setSelection] = useState<{
    routeParam?: string;
    routeId: string;
  }>();
  const [routeSearchText, setRouteSearchText] = useState('');
  const [directionSelection, setDirectionSelection] = useState<{
    routeId: string;
    directionId: TransitDirectionId;
  }>();
  const routeSearchTerm = useDebouncedValue(
    routeSearchText.trim().replace(/\s+/g, ' '),
    250,
  );
  const online = useOnlineStatus();
  const passengerLocation = usePassengerLocation();
  const nearby = useNearby(params.routeId ? undefined : passengerLocation.coordinate);
  const routeOptions = useMemo(() => nearbyRouteOptions(nearby.data), [nearby.data]);
  const routeSearch = useRouteSearch(routeSearchTerm);
  const locallySelectedRouteId = selection && selection.routeParam === params.routeId
    ? selection.routeId
    : undefined;
  const routeId = locallySelectedRouteId ?? params.routeId ?? routeOptions[0]?.routeId;
  const selectedDirectionId = selectedDirectionForRoute(directionSelection, routeId);
  const allDirectionsQuery = useReliability(routeId);
  const directionQuery = useReliability(
    routeId,
    selectedDirectionId,
    selectedDirectionId !== undefined,
  );
  const query = selectedDirectionId === undefined
    ? allDirectionsQuery
    : directionQuery;
  const issues = useIssuePatterns(routeId, selectedDirectionId);
  const nationalIssues = useNationalIssuePatterns();
  const operatorReliability = useOperatorReliability();
  const capabilities = useSourceCapabilities();
  const favoriteLines = useFavoriteLines();
  const data = query.data;

  return (
    <ScrollView
      contentInsetAdjustmentBehavior="automatic"
      contentContainerStyle={{ padding: 18, paddingTop: Platform.OS === 'web' ? 82 : 18, paddingBottom: 40, gap: 16 }}>
      <OfflineDataNotice
        online={online}
        updatedAt={Math.max(
          nearby.dataUpdatedAt,
          query.dataUpdatedAt,
          allDirectionsQuery.dataUpdatedAt,
          issues.dataUpdatedAt,
          nationalIssues.dataUpdatedAt,
          operatorReliability.dataUpdatedAt,
          capabilities.dataUpdatedAt,
          routeSearch.dataUpdatedAt,
        ) || undefined}
      />
      <SectionCard
        title="חיפוש קו בכל הארץ"
        eyebrow={dataEnvironmentEyebrow(dataEnvironment)}
      >
        <TextInput
          accessibilityLabel="חיפוש לפי מספר קו, מפעיל או מסלול"
          value={routeSearchText}
          onChangeText={setRouteSearchText}
          placeholder="מספר קו, מפעיל או מסלול"
          placeholderTextColor={colors.secondaryLabel}
          autoCapitalize="none"
          autoCorrect={false}
          maxLength={80}
          returnKeyType="search"
          style={{
            minHeight: 48,
            borderWidth: 1,
            borderColor: colors.separator,
            borderRadius: 14,
            paddingHorizontal: 13,
            color: colors.label,
            backgroundColor: colors.elevated,
            textAlign: 'right',
            writingDirection: 'rtl',
          }}
        />
        {!routeSearchText.trim() ? (
          <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, lineHeight: 18, textAlign: 'right' }}>
            אפשר למצוא אוטובוס, רכבת ישראל או רכבת קלה גם כשהקו אינו עובר לידכם.
          </Text>
        ) : null}
        {routeSearch.isFetching ? (
          <Text accessibilityLiveRegion="polite" selectable style={{ color: colors.secondaryLabel, textAlign: 'right' }}>
            מחפשים בלוח הזמנים הארצי…
          </Text>
        ) : null}
        {routeSearch.error && !routeSearch.data ? (
          <View style={{ gap: 7 }}>
            <Text accessibilityRole="alert" selectable style={{ color: colors.red, textAlign: 'right' }}>
              לא ניתן לחפש קווים כרגע.
            </Text>
            <Pressable accessibilityRole="button" onPress={() => void routeSearch.refetch()}>
              <Text style={{ color: colors.primary, fontFamily: fonts.black, textAlign: 'right' }}>ניסיון נוסף</Text>
            </Pressable>
          </View>
        ) : null}
        {routeSearchTerm && routeSearch.data && !routeSearch.data.results.length && !routeSearch.isFetching ? (
          <Text selectable style={{ color: colors.secondaryLabel, textAlign: 'right' }}>
            לא נמצא קו תואם. אפשר לנסות מספר קו, שם מפעיל או יעד אחר.
          </Text>
        ) : null}
        {routeSearch.data?.results.map((route) => (
          <RouteSearchRow
            key={route.routeId}
            route={route}
            onSelect={() => {
              setSelection({ routeParam: params.routeId, routeId: route.routeId });
              setRouteSearchText('');
            }}
          />
        ))}
        {routeSearchTerm && routeSearch.data?.results.length ? (
          <Text selectable style={{ color: colors.secondaryLabel, fontSize: 11, textAlign: 'right' }}>
            מקור: {routeSearch.data.attribution}
          </Text>
        ) : null}
      </SectionCard>

      {!params.routeId && !passengerLocation.coordinate ? (
        <SectionCard title="אמינות הקווים לידך">
          <Text selectable style={{ color: colors.secondaryLabel, textAlign: 'right', lineHeight: 20 }}>
            בחרו מיקום כדי לזהות קו סמוך. המיקום אינו נשמר כהיסטוריה.
          </Text>
          <Pressable
            accessibilityRole="button"
            disabled={passengerLocation.locating}
            onPress={() => void passengerLocation.locate()}
            style={{ paddingVertical: 8 }}
          >
            <Text style={{ color: colors.primary, fontFamily: fonts.black, textAlign: 'right' }}>
              {passengerLocation.locating ? 'מאתרים את המיקום…' : 'בחירת המיקום הנוכחי'}
            </Text>
          </Pressable>
          {passengerLocation.message ? (
            <Text accessibilityRole="alert" selectable style={{ color: colors.secondaryLabel, fontSize: 12, textAlign: 'right' }}>
              {passengerLocation.message}
            </Text>
          ) : null}
        </SectionCard>
      ) : null}

      {routeOptions.length ? (
        <SectionCard
          title="בחירת קו לבדיקה"
          eyebrow={`${routeOptions.length} ${routeOptions.length === 1 ? 'קו סמוך' : 'קווים סמוכים'}`}
        >
          <View accessibilityRole="radiogroup" style={{ flexDirection: 'row-reverse', flexWrap: 'wrap', gap: 8 }}>
            {routeOptions.map((option) => {
              const selected = option.routeId === routeId;
              return (
                <Pressable
                  key={option.routeId}
                  accessibilityRole="radio"
                  accessibilityLabel={`בדיקת אמינות קו ${option.line}`}
                  aria-checked={selected}
                  accessibilityState={{ checked: selected }}
                  onPress={() => setSelection({
                    routeParam: params.routeId,
                    routeId: option.routeId,
                  })}
                  style={{
                    minHeight: 44,
                    minWidth: 60,
                    borderRadius: 14,
                    borderCurve: 'continuous',
                    borderWidth: 1,
                    borderColor: selected ? colors.primary : colors.separator,
                    backgroundColor: selected ? colors.primary : colors.elevated,
                    alignItems: 'center',
                    justifyContent: 'center',
                    paddingHorizontal: 14,
                    paddingVertical: 9,
                  }}
                >
                  <Text style={{ color: selected ? colors.white : colors.label, fontFamily: fonts.black }}>
                    {option.line}
                  </Text>
                </Pressable>
              );
            })}
          </View>
          <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, lineHeight: 18, textAlign: 'right' }}>
            הקווים מזוהים מהתחנות שסביב המיקום שבחרתם. בחירת קו אינה שומרת את המיקום.
          </Text>
        </SectionCard>
      ) : null}

      <SectionCard
        title="מצב מקורות התחבורה"
        eyebrow={sourceStatusEyebrow({
          dataEnvironment,
          online,
          refreshFailed: Boolean(capabilities.error),
        })}
      >
        {capabilities.isLoading ? (
          <Text selectable style={{ color: colors.secondaryLabel, textAlign: 'right' }}>בודקים את מקורות המידע…</Text>
        ) : capabilities.error && !capabilities.data ? (
          <View style={{ gap: 8 }}>
            <Text selectable style={{ color: colors.red, fontFamily: fonts.bold, textAlign: 'right' }}>
              לא ניתן לבדוק כרגע את מצב המקורות.
            </Text>
            <Pressable accessibilityRole="button" onPress={() => void capabilities.refetch()}>
              <Text style={{ color: colors.primary, fontFamily: fonts.black, textAlign: 'right' }}>ניסיון נוסף</Text>
            </Pressable>
          </View>
        ) : (
          capabilities.data?.map((source, index) => (
            <SourceCapabilityRow
              key={source.sourceId}
              source={source}
              separated={index > 0}
              fixtureMode={fixtureMode}
              liveStatusUnavailable={!online || Boolean(capabilities.error)}
            />
          ))
        )}
        <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, lineHeight: 18, textAlign: 'right' }}>
          {fixtureMode
            ? dataEnvironmentNotice(dataEnvironment)
            : '“לוחות זמנים בלבד” פירושו שאין אות חי מורשה. היעדר אות לעולם אינו מוצג כביטול.'}
        </Text>
      </SectionCard>

      {nearby.isLoading || query.isLoading || issues.isLoading ? <LoadingState label="מחשבים תמונת אמינות…" /> : null}
      {nearby.error && !nearby.data ? <ErrorState message={nearby.error.message} retry={() => void nearby.refetch()} /> : null}
      {query.error && !query.data ? <ErrorState message={query.error.message} retry={() => void query.refetch()} /> : null}
      {issues.error && !issues.data ? <ErrorState message={issues.error.message} retry={() => void issues.refetch()} /> : null}
      {data ? (
        <>
          <DirectionReliabilityFilter
            directions={allDirectionsQuery.data?.availableDirections ?? data.availableDirections ?? []}
            selectedDirectionId={selectedDirectionId}
            onSelect={(directionId) => setDirectionSelection(
              directionId === undefined || !routeId
                ? undefined
                : { routeId, directionId },
            )}
          />
          <SectionCard eyebrow={`${data.operator} · ${data.periodLabel}`}>
            <View style={{ flexDirection: 'row-reverse', alignItems: 'center', justifyContent: 'space-between' }}>
              <View>
                <Text selectable style={{ color: colors.label, fontSize: 31, fontFamily: fonts.black, textAlign: 'right' }}>קו {data.lineLabel}</Text>
                <Text selectable style={{ color: colors.secondaryLabel, textAlign: 'right' }}>{data.sampleSize.toLocaleString('he-IL')} נסיעות מתוכננות</Text>
              </View>
              <View style={{ backgroundColor: colors.primarySoft, borderRadius: 999, width: 72, height: 72, alignItems: 'center', justifyContent: 'center' }}>
                <Text selectable style={{ color: colors.primary, fontFamily: fonts.black, fontSize: 18 }}>{data.coveragePercent}%</Text>
                <Text style={{ color: colors.primary, fontSize: 10 }}>כיסוי</Text>
              </View>
            </View>
            <Pressable accessibilityRole="button" onPress={() => favoriteLines.toggle(data)} style={{ alignSelf: 'flex-end', paddingVertical: 6 }}>
              <Text style={{ color: colors.primary, fontFamily: fonts.black, textAlign: 'right' }}>
                {favoriteLines.isFavorite(data.lineId) ? 'הסרת הקו מהשמורים' : 'שמירת הקו'}
              </Text>
            </Pressable>
          </SectionCard>

          <View style={{ flexDirection: 'row-reverse', flexWrap: 'wrap', gap: 10 }}>
            {data.metrics.map((metric) => <MetricCard key={metric.label} metric={metric} />)}
          </View>
          {data.comparisonPeriodLabel && data.metrics.some((metric) => metric.trend !== undefined) ? (
            <Text
              selectable
              style={{ color: colors.secondaryLabel, fontSize: 12, lineHeight: 18, textAlign: 'right', writingDirection: 'rtl' }}
            >
              {data.comparisonPeriodLabel}. מגמה מוצגת רק כשבשתי התקופות יש מדגם וכיסוי ראיות מספיקים.
            </Text>
          ) : null}

          <DelayDistributionSection distribution={data.delayDistribution} />

          <WeekdayReliabilitySection weekdays={data.byWeekday} />

          {data.byHour.length ? (
            <SectionCard title="מה קורה בשעות העומס?" eyebrow="אחוז נסיעות שנצפו">
              <View style={{ height: 160, flexDirection: 'row', alignItems: 'flex-end', gap: 9, paddingTop: 10 }}>
                {data.byHour.map((point) => (
                  <View key={point.hour} style={{ flex: 1, alignItems: 'center', gap: 6 }}>
                    <Text selectable style={{ color: colors.secondaryLabel, fontSize: 10 }}>{point.observedPercent === null ? '—' : `${point.observedPercent}%`}</Text>
                    <View style={{ width: '100%', height: Math.max(25, (point.observedPercent ?? 0) * 1.1), backgroundColor: point.observedPercent === null ? colors.separator : point.observedPercent < 92 ? colors.amber : colors.primary, borderRadius: 7, borderCurve: 'continuous' }} />
                    <Text selectable style={{ color: colors.secondaryLabel, fontSize: 10, fontVariant: ['tabular-nums'] }}>{point.hour}:00</Text>
                  </View>
                ))}
              </View>
            </SectionCard>
          ) : (
            <SectionCard title="עדיין אין היסטוריה לפי שעה">
              <Text selectable style={{ color: colors.secondaryLabel, lineHeight: 20, textAlign: 'right' }}>
                נציג כאן שעות בעייתיות רק לאחר שיהיו מספיק נסיעות מתוכננות וראיות שניתן לפתור.
              </Text>
            </SectionCard>
          )}

          <SectionCard title="מה המספרים לא אומרים">
            <Text selectable style={{ color: colors.secondaryLabel, lineHeight: 21, textAlign: 'right' }}>
              “לא נצפה” אינו בהכרח “לא פעל”. רק נסיעות עם ראיות מספיקות נכנסות לתוויות חזקות. הכיסוי מוצג כדי שלא נסתיר חורים במידע.
            </Text>
            {data.measurementStatus === 'learning' ? (
              <Text selectable style={{ color: colors.amber, fontFamily: fonts.bold, lineHeight: 21, textAlign: 'right' }}>
                המדגם עדיין בלמידה. אין להסיק ממנו ציון לקו עד שהכיסוי וגודל המדגם יגדלו.
              </Text>
            ) : null}
          </SectionCard>

          {issues.data?.patterns.length ? (
            <SectionCard
              title="דפוסים שנוסעים תיעדו"
              eyebrow={`${issues.data.periodLabel} · לפי תחנה, נסיעה וכיוון`}
            >
              {issues.data.patterns.slice(0, 5).map((pattern) => (
                <View
                  key={pattern.id}
                  style={{
                    borderTopWidth: 1,
                    borderTopColor: colors.separator,
                    paddingTop: 12,
                    gap: 5,
                  }}
                >
                  <View style={{ flexDirection: 'row-reverse', justifyContent: 'space-between', gap: 12 }}>
                    <Text selectable style={{ color: colors.label, fontFamily: fonts.bold, textAlign: 'right', flex: 1 }}>
                      {reportCopy[pattern.reportType].label} · {pattern.stopName}
                      {pattern.directionLabel ? ` · לכיוון ${pattern.directionLabel}` : ''}
                    </Text>
                    <Text
                      selectable
                      style={{
                        color: pattern.measurementStatus === 'eligible' ? colors.primary : colors.amber,
                        fontFamily: fonts.bold,
                        fontSize: 12,
                      }}
                    >
                      {pattern.measurementStatus === 'eligible' ? 'דפוס מאומת' : 'עדיין בלמידה'}
                    </Text>
                  </View>
                  <Text selectable style={{ color: colors.secondaryLabel, textAlign: 'right', lineHeight: 20 }}>
                    {pattern.corroboratedIncidents} {pattern.corroboratedIncidents === 1 ? 'אירוע' : 'אירועים'} עם אישורים עצמאיים מתוך {pattern.affectedJourneys} נסיעות שונות
                    {pattern.peakHour === null ? '' : ` · שכיח יותר סביב ${pattern.peakHour}:00`}
                  </Text>
                  {pattern.scheduledStopCalls !== null && pattern.participationCoveragePercent !== null ? (
                    <View style={{ gap: 2 }}>
                      <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, textAlign: 'right', lineHeight: 18 }}>
                        השתתפות נוסעים: {pattern.participatingStopCalls} מתוך {pattern.scheduledStopCalls} קריאות תחנה מתוכננות ({pattern.participationCoveragePercent}%)
                      </Text>
                      <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, textAlign: 'right', lineHeight: 18 }}>
                        {pattern.scheduledStopCallsSource === 'versioned_gtfs_archive'
                          ? `מקור המכנה: ארכיון גרסאות GTFS · ${pattern.scheduleHistoryCoveredDays}/${pattern.scheduleHistoryTotalDays} ימים · ${pattern.scheduleHistoryVersionCount} גרסאות רשמיות`
                          : `מקור המכנה: שחזור מגרסת GTFS הפעילה · הארכיון מכסה ${pattern.scheduleHistoryCoveredDays}/${pattern.scheduleHistoryTotalDays} ימים (${pattern.scheduleHistoryCoveragePercent ?? 0}%)`}
                      </Text>
                    </View>
                  ) : (
                    <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, textAlign: 'right', lineHeight: 18 }}>
                      מכנה קריאות התחנה הרשמי אינו זמין כרגע; לא מוצג אחוז.
                    </Text>
                  )}
                  {pattern.rateMeasurementStatus === 'eligible'
                    && pattern.corroboratedIncidentPercentOfParticipatingCalls !== null ? (
                      <Text selectable style={{ color: colors.primary, fontSize: 12, fontFamily: fonts.bold, textAlign: 'right', lineHeight: 18 }}>
                        {pattern.corroboratedIncidentPercentOfParticipatingCalls}% מהקריאות שבהן נוסעים השתתפו כללו אירוע מאומת מסוג זה
                      </Text>
                    ) : pattern.rateMeasurementStatus === 'learning' ? (
                      <Text selectable style={{ color: colors.amber, fontSize: 12, fontFamily: fonts.bold, textAlign: 'right', lineHeight: 18 }}>
                        {pattern.scheduledStopCallsSource === 'current_gtfs_reconstruction'
                          ? 'אחוז האירוע עדיין בלמידה: נדרש כיסוי מלא של ארכיון גרסאות GTFS; שחזור מהגרסה הפעילה אינו מספיק לפרסום אחוז.'
                          : 'אחוז האירוע עדיין בלמידה: נדרשות לפחות 30 קריאות עם השתתפות וכיסוי נוסעים של 20%.'}
                      </Text>
                    ) : null}
                </View>
              ))}
              <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, lineHeight: 18, textAlign: 'right' }}>
                דיווח יחיד לעולם לא יוצר דפוס. אירועים חוזרים נספרים רק פעם אחת לכל רכב ותחנה. אחוז, כשהוא זמין, מתאר רק קריאות שבהן הייתה השתתפות של נוסעים — לא את שיעור הכשל של הקו כולו.
              </Text>
              {selectedDirectionId !== undefined && data.selectedDirectionLabel ? (
                <Text selectable style={{ color: colors.primary, fontSize: 12, fontFamily: fonts.bold, lineHeight: 18, textAlign: 'right' }}>
                  גם דפוסי הנוסעים מסוננים כעת לכיוון {data.selectedDirectionLabel}.
                </Text>
              ) : null}
            </SectionCard>
          ) : selectedDirectionId !== undefined && issues.data ? (
            <SectionCard title="אין עדיין דפוס נוסעים לכיוון הזה">
              <Text selectable style={{ color: colors.secondaryLabel, lineHeight: 20, textAlign: 'right' }}>
                לא נמצאו מספיק אירועים נפרדים ומאומתים בכיוון שנבחר. דיווח יחיד אינו יוצר דפוס.
              </Text>
            </SectionCard>
          ) : null}
        </>
      ) : null}
      <OperatorReliabilitySection
        summary={operatorReliability.data}
        loading={operatorReliability.isLoading}
        failed={Boolean(operatorReliability.error)}
        fixtureMode={fixtureMode}
        retry={() => void operatorReliability.refetch()}
      />
      <AreaAccountability
        summary={nationalIssues.data}
        loading={nationalIssues.isLoading}
        failed={Boolean(nationalIssues.error)}
        fixtureMode={fixtureMode}
        retry={() => void nationalIssues.refetch()}
      />
    </ScrollView>
  );
}

function RouteSearchRow({
  route,
  onSelect,
}: {
  route: RouteSearchItem;
  onSelect: () => void;
}) {
  const destinations = route.destinations.slice(0, 2).join(' ↔ ');
  const operatorAndMode = route.operatorName === modeLabels[route.mode]
    ? route.operatorName
    : `${route.operatorName} · ${modeLabels[route.mode]}`;
  const badgeColor = route.color ?? colors.primary;
  const badgeTextColor = contrastingTextColor(badgeColor);
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`פתיחת אמינות קו ${route.lineLabel} של ${route.operatorName}`}
      onPress={onSelect}
      style={{
        minHeight: 58,
        borderTopWidth: 1,
        borderTopColor: colors.separator,
        paddingVertical: 11,
        flexDirection: 'row-reverse',
        alignItems: 'center',
        gap: 12,
      }}
    >
      <View
        style={{
          minWidth: 54,
          minHeight: 42,
          borderRadius: 12,
          borderCurve: 'continuous',
          backgroundColor: badgeColor,
          alignItems: 'center',
          justifyContent: 'center',
          paddingHorizontal: 9,
        }}
      >
        <Text selectable style={{ color: badgeTextColor, fontFamily: fonts.black, fontSize: 16 }}>
          {route.lineLabel}
        </Text>
      </View>
      <View style={{ flex: 1, gap: 3 }}>
        <Text selectable style={{ color: colors.label, fontFamily: fonts.black, textAlign: 'right' }}>
          {operatorAndMode}
        </Text>
        {route.longName ? (
          <Text selectable numberOfLines={1} style={{ color: colors.secondaryLabel, fontSize: 12, textAlign: 'right' }}>
            {route.longName}
          </Text>
        ) : null}
        {destinations ? (
          <Text selectable numberOfLines={1} style={{ color: colors.secondaryLabel, fontSize: 11, textAlign: 'right' }}>
            כיוונים: {destinations}
          </Text>
        ) : null}
      </View>
      <Text accessibilityElementsHidden importantForAccessibility="no-hide-descendants" style={{ color: colors.primary, fontSize: 22 }}>
        ‹
      </Text>
    </Pressable>
  );
}

function SourceCapabilityRow({
  source,
  separated,
  fixtureMode,
  liveStatusUnavailable,
}: {
  source: SourceCapability;
  separated: boolean;
  fixtureMode: boolean;
  liveStatusUnavailable: boolean;
}) {
  const presentation = describeSourceCapability(source, {
    fixtureMode,
    liveStatusUnavailable,
  });
  const tone = sourceTone(presentation.statusTone);
  const officialAlertsTone = presentation.officialAlertsTone
    ? sourceTone(presentation.officialAlertsTone)
    : undefined;
  return (
    <View
      style={{
        borderTopWidth: separated ? 1 : 0,
        borderTopColor: colors.separator,
        paddingTop: separated ? 12 : 0,
        gap: 5,
      }}
    >
      <View style={{ flexDirection: 'row-reverse', alignItems: 'center', justifyContent: 'space-between', gap: 12 }}>
        <Text selectable style={{ color: colors.label, fontFamily: fonts.black, textAlign: 'right', flex: 1 }}>
          {source.label}
        </Text>
        <View style={{ backgroundColor: tone.backgroundColor, borderRadius: 999, paddingHorizontal: 9, paddingVertical: 5 }}>
          <Text selectable style={{ color: tone.color, fontSize: 11, fontFamily: fonts.black }}>
            {presentation.statusLabel}
          </Text>
        </View>
      </View>
      <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, lineHeight: 18, textAlign: 'right' }}>
        {presentation.availableLabel}
      </Text>
      <Text selectable style={{ color: tone.color, fontSize: 12, lineHeight: 18, textAlign: 'right' }}>
        {presentation.explanation}
      </Text>
      {presentation.officialAlertsLabel && officialAlertsTone ? (
        <View style={{
          backgroundColor: officialAlertsTone.backgroundColor,
          borderRadius: 12,
          gap: 3,
          marginTop: 4,
          padding: 9,
        }}>
          <Text selectable style={{ color: officialAlertsTone.color, fontSize: 11, fontFamily: fonts.black, textAlign: 'right' }}>
            {presentation.officialAlertsLabel}
          </Text>
          <Text selectable style={{ color: officialAlertsTone.color, fontSize: 11, lineHeight: 17, textAlign: 'right' }}>
            {presentation.officialAlertsExplanation}
          </Text>
        </View>
      ) : null}
    </View>
  );
}

function useDebouncedValue<T>(value: T, delay: number): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const timeout = setTimeout(() => setDebounced(value), delay);
    return () => clearTimeout(timeout);
  }, [delay, value]);
  return debounced;
}

const modeLabels: Record<Exclude<TransitMode, 'walk'>, string> = {
  bus: 'אוטובוס',
  rail: 'רכבת ישראל',
  light_rail: 'רכבת קלה',
};

function contrastingTextColor(hex: string): ColorValue {
  const match = /^#([0-9A-F]{6})$/i.exec(hex);
  if (!match) return colors.white;
  const value = Number.parseInt(match[1], 16);
  const linear = (channel: number) => {
    const normalized = channel / 255;
    return normalized <= 0.03928
      ? normalized / 12.92
      : ((normalized + 0.055) / 1.055) ** 2.4;
  };
  const luminance = (
    linear((value >> 16) & 255) * 0.2126
    + linear((value >> 8) & 255) * 0.7152
    + linear(value & 255) * 0.0722
  );
  return luminance > 0.179
    ? colors.label
    : colors.white;
}

function sourceTone(tone: SourceStatusTone) {
  if (tone === 'positive') return { color: colors.primary, backgroundColor: colors.primarySoft };
  if (tone === 'warning') return { color: colors.amber, backgroundColor: colors.amberSoft };
  if (tone === 'danger') return { color: colors.red, backgroundColor: colors.redSoft };
  return { color: colors.secondaryLabel, backgroundColor: colors.background };
}

function sourceStatusEyebrow({
  dataEnvironment,
  online,
  refreshFailed,
}: {
  dataEnvironment: RuntimeDataEnvironment;
  online: boolean;
  refreshFailed: boolean;
}) {
  if (dataEnvironment === 'local_demo') return 'הדגמה מקומית — לא בדיקת מקור חי';
  if (dataEnvironment === 'server_demo') return 'שרת הדגמה — לא בדיקת מקור חי';
  if (dataEnvironment === 'server_unknown') return 'מקור השרת טרם אומת — אין מצב חי';
  if (!online) return 'אין חיבור — לא מציגים מצב חי';
  if (refreshFailed) return 'רענון המקורות נכשל — לא מציגים מצב חי';
  return 'מה באמת חי עכשיו';
}

function dataEnvironmentEyebrow(environment: RuntimeDataEnvironment) {
  if (environment === 'official') return 'לפי לוח הזמנים הרשמי';
  if (environment === 'server_demo') return 'שרת הדגמה — לא מידע רשמי';
  if (environment === 'server_unknown') return 'מקור השרת טרם אומת';
  return 'הדגמה מקומית';
}

function dataEnvironmentNotice(environment: RuntimeDataEnvironment) {
  if (environment === 'server_demo') {
    return 'המצבים כאן הגיעו משרת הדגמה ואינם מידע רשמי פעיל.';
  }
  if (environment === 'server_unknown') {
    return 'השרת לא סיפק הוכחת מקור תקפה, ולכן אין להציג את הנתונים כרשמיים או חיים.';
  }
  return 'המצבים כאן מדגימים את שפת המוצר ואינם מגיעים משרת ייצור.';
}
