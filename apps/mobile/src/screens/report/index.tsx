import type { ActivePassengerReport, Arrival, ReportType } from '@derech/contracts';
import { useLocalSearchParams } from 'expo-router';
import { useMemo, useRef, useState } from 'react';
import { ActivityIndicator, Linking, Platform, Pressable, ScrollView, View } from 'react-native';

import { ArrivalRow } from '@/components/arrival-row';
import { OfflineDataNotice } from '@/components/offline-data-notice';
import { PrimaryButton } from '@/components/primary-button';
import { SectionCard } from '@/components/section-card';
import { Text } from '@/components/text';
import { reportCopy } from '@/content/he';
import { arrivalWithoutLiveEvidence, useOnlineStatus } from '@/hooks/use-connectivity';
import {
  useActiveReports,
  useConfirmReport,
  useJourneyPoint,
  useNearby,
  useSubmitReport,
} from '@/hooks/use-transit-data';
import { usePassengerLocation } from '@/location/passenger-location';
import { ActiveReportCard } from '@/reporting/active-report-card';
import { activeReportIsFresh, prioritizedActiveReports } from '@/reporting/active-report-candidates';
import {
  includeExactReportChoice,
  resolveReportChoice,
} from '@/reporting/report-choice-selection';
import { reportJourneyChoiceCopy } from '@/reporting/report-journey-choice';
import { reportTypeAvailable, reportTypeParam } from '@/reporting/quick-report';
import {
  activeReportsLoadFeedback,
  confirmationApiErrorFeedback,
  distantLocationFeedback,
  expiredConfirmationFeedback,
  inaccurateLocationFeedback,
  locationFailureFeedback,
  offlineConfirmationFeedback,
  offlineReportFeedback,
  outsideReportWindowFeedback,
  reportApiErrorFeedback,
  type ReportFeedback,
} from '@/reporting/report-submit-feedback';
import { colors } from '@/theme/colors';
import { fonts } from '@/theme/type';
import { distanceMeters } from '@/utils/geo';

const reportTypes: ReportType[] = [
  'arrived', 'did_not_arrive', 'passed_without_stopping', 'completely_full',
  'wrong_prediction', 'wrong_stop_or_platform', 'route_changed', 'accessibility_problem',
];

export function ReportScreen() {
  const params = useLocalSearchParams<{
    focusReportId?: string | string[];
    journeyPointId?: string | string[];
    reportType?: string | string[];
  }>();
  const focusReportId = Array.isArray(params.focusReportId)
    ? params.focusReportId[0]
    : params.focusReportId;
  const journeyPointId = Array.isArray(params.journeyPointId)
    ? params.journeyPointId[0]
    : params.journeyPointId;
  const requestedReportType = reportTypeParam(params.reportType);
  const passengerLocation = usePassengerLocation();
  const nearby = useNearby(passengerLocation.coordinate);
  const journeyPoint = useJourneyPoint(journeyPointId);
  const mutation = useSubmitReport();
  const reportTypeContext = `${journeyPointId ?? 'nearby'}:${requestedReportType ?? 'default'}`;
  const [reportTypeSelection, setReportTypeSelection] = useState<{
    context: string;
    type: ReportType;
  }>();
  const selectedType = reportTypeSelection?.context === reportTypeContext
    ? reportTypeSelection.type
    : requestedReportType ?? 'arrived';
  const [selection, setSelection] = useState<{ context: string; arrivalId: string }>();
  const [localFeedback, setLocalFeedback] = useState<ReportFeedback>();
  const [confirmationFeedback, setConfirmationFeedback] = useState<ReportFeedback>();
  const [dismissedReportIds, setDismissedReportIds] = useState<string[]>([]);
  const evidenceActionRef = useRef(false);
  const [evidenceAction, setEvidenceAction] = useState<
    { kind: 'submit' } | { kind: 'confirmation'; reportId: string }
  >();
  const online = useOnlineStatus();

  const choices = useMemo(
    () => includeExactReportChoice(
      nearby.data?.flatMap((point) => point.arrivals.map((arrival) => ({
        arrival: arrivalWithoutLiveEvidence(arrival, online),
        pointCoordinate: point.coordinate,
      }))) ?? [],
      journeyPoint.data
        ? {
            arrival: arrivalWithoutLiveEvidence(journeyPoint.data.arrival, online),
            pointCoordinate: journeyPoint.data.point.coordinate,
          }
        : undefined,
    ),
    [journeyPoint.data, nearby.data, online],
  );
  const selectionContext = journeyPointId ?? 'nearby';
  const explicitArrivalId = selection?.context === selectionContext
    ? selection.arrivalId
    : undefined;
  const {
    displayedChoices,
    explicitChoice,
    requestedChoice,
    selected,
  } = useMemo(() => resolveReportChoice(choices, {
    requestedJourneyPointId: journeyPointId,
    explicitArrivalId,
  }), [choices, explicitArrivalId, journeyPointId]);
  const activeReports = useActiveReports(online ? selected?.arrival.journeyPointId : undefined);
  const displayedActiveReports = useMemo(
    () => prioritizedActiveReports(activeReports.data, focusReportId)
      .filter((report) => !dismissedReportIds.includes(report.id)),
    [activeReports.data, dismissedReportIds, focusReportId],
  );
  const confirmationMutation = useConfirmReport();
  const exactTargetPending = Boolean(
    journeyPointId && journeyPoint.isFetching && !requestedChoice,
  );
  const exactTargetFailed = Boolean(
    journeyPointId && journeyPoint.isError && !requestedChoice,
  );
  const apiFeedback = mutation.error ? reportApiErrorFeedback(mutation.error) : undefined;
  const submissionLocked = Boolean(mutation.data?.accepted || apiFeedback?.locksSubmission);
  const evidenceBusy = Boolean(
    evidenceAction || mutation.isPending || confirmationMutation.isPending,
  );

  function beginEvidenceAction(
    action: { kind: 'submit' } | { kind: 'confirmation'; reportId: string },
  ) {
    if (evidenceActionRef.current) return false;
    evidenceActionRef.current = true;
    setEvidenceAction(action);
    return true;
  }

  function endEvidenceAction() {
    evidenceActionRef.current = false;
    setEvidenceAction(undefined);
  }

  function dismissActiveReport(reportId: string) {
    setDismissedReportIds((current) => current.includes(reportId)
      ? current
      : [...current, reportId]);
  }

  async function submit() {
    if (!selected || submissionLocked || evidenceActionRef.current) return;
    setLocalFeedback(undefined);
    if (!submissionLocked) mutation.reset();
    if (!online) {
      setLocalFeedback(offlineReportFeedback());
      return;
    }
    if (!reportTypeAvailable(selected.arrival, selectedType)) {
      setLocalFeedback(outsideReportWindowFeedback(selectedType === 'did_not_arrive'));
      return;
    }
    if (!beginEvidenceAction({ kind: 'submit' })) return;
    try {
      const located = await passengerLocation.locate();
      if (!located.ok) {
        setLocalFeedback(locationFailureFeedback(located.reason));
        return;
      }
      if (located.accuracyMeters > 100) {
        setLocalFeedback(inaccurateLocationFeedback(located.accuracyMeters));
        return;
      }
      const proximity = distanceMeters(located.coordinate, selected.pointCoordinate);
      if (proximity > 250) {
        setLocalFeedback(distantLocationFeedback(proximity));
        return;
      }
      await mutation.mutateAsync({
        journeyPointId: selected.arrival.journeyPointId,
        type: selectedType,
        occurredAt: new Date().toISOString(),
        expectedAt: selected.arrival.expectedAt,
        location: located.coordinate,
        horizontalAccuracyMeters: located.accuracyMeters,
      });
    } catch {
      // The mutation retains its localized error for the structured feedback card.
    } finally {
      endEvidenceAction();
    }
  }

  async function confirmActiveReport(report: ActivePassengerReport, agrees: boolean) {
    if (!selected || evidenceActionRef.current) return;
    setConfirmationFeedback(undefined);
    confirmationMutation.reset();
    if (!online) {
      setConfirmationFeedback(offlineConfirmationFeedback());
      return;
    }
    if (!activeReportIsFresh(report)) {
      setConfirmationFeedback(expiredConfirmationFeedback());
      dismissActiveReport(report.id);
      return;
    }
    if (!beginEvidenceAction({ kind: 'confirmation', reportId: report.id })) return;
    try {
      const located = await passengerLocation.locate();
      if (!located.ok) {
        setConfirmationFeedback(locationFailureFeedback(located.reason));
        return;
      }
      if (located.accuracyMeters > 100) {
        setConfirmationFeedback(inaccurateLocationFeedback(located.accuracyMeters));
        return;
      }
      const proximity = distanceMeters(located.coordinate, selected.pointCoordinate);
      if (proximity > 250) {
        setConfirmationFeedback(distantLocationFeedback(proximity));
        return;
      }
      const receipt = await confirmationMutation.mutateAsync({
        reportId: report.id,
        journeyPointId: selected.arrival.journeyPointId,
        confirmation: {
          agrees,
          occurredAt: new Date().toISOString(),
          location: located.coordinate,
          horizontalAccuracyMeters: located.accuracyMeters,
        },
      });
      dismissActiveReport(report.id);
      setConfirmationFeedback({
        title: agrees ? 'האישור נשמר' : 'המידע הסותר נשמר',
        detail: receipt.message,
        tone: 'success',
      });
    } catch (error) {
      const feedback = confirmationApiErrorFeedback(error);
      setConfirmationFeedback(feedback);
      if (feedback.dismissesReport) dismissActiveReport(report.id);
    } finally {
      endEvidenceAction();
    }
  }

  return (
    <ScrollView
      contentInsetAdjustmentBehavior="automatic"
      contentContainerStyle={{ padding: 18, paddingTop: Platform.OS === 'web' ? 82 : 18, paddingBottom: 40, gap: 16 }}>
      <View style={{ backgroundColor: colors.primarySoft, borderRadius: 18, borderCurve: 'continuous', padding: 14, gap: 4 }}>
        <Text selectable style={{ color: colors.primary, fontFamily: fonts.bold, textAlign: 'right' }}>המיקום בודק זכאות — ולא נשמר</Text>
        <Text selectable style={{ color: colors.label, lineHeight: 20, textAlign: 'right' }}>
          נשמור רק טווח מרחק מהתחנה, דיוק ושעת הדיווח. אדם אחד לא יכול לבטל נסיעה.
        </Text>
      </View>

      <OfflineDataNotice online={online} updatedAt={nearby.dataUpdatedAt || undefined} />

      <Pressable
        accessibilityRole="button"
        accessibilityState={{ busy: passengerLocation.locating, disabled: passengerLocation.locating || evidenceBusy }}
        disabled={passengerLocation.locating || evidenceBusy}
        onPress={() => void passengerLocation.locate()}
        style={{ alignSelf: 'flex-end', paddingVertical: 7, paddingHorizontal: 4 }}
      >
        <Text style={{ color: colors.primary, fontFamily: fonts.black, textAlign: 'right' }}>
          {passengerLocation.locating
            ? 'מאתרים נסיעות לידך…'
            : passengerLocation.coordinate ? 'עדכון המיקום והנסיעות' : 'מציאת נסיעות לידי'}
        </Text>
      </Pressable>
      {passengerLocation.message ? (
        <Text accessibilityRole="alert" selectable style={{ color: colors.secondaryLabel, fontSize: 12, textAlign: 'right' }}>
          {passengerLocation.message}
        </Text>
      ) : null}

      <SectionCard
        title="על איזו נסיעה מדווחים?"
        eyebrow={requestedChoice
          ? 'הנסיעה הפעילה נבחרה לפי המזהה הרשמי'
          : explicitChoice ? 'נסיעה אחרת נבחרה במפורש' : undefined}
      >
        {!choices.length && !nearby.isFetching && !journeyPointId ? (
          <Text selectable style={{ color: colors.secondaryLabel, textAlign: 'right', lineHeight: 20 }}>
            בחרו את המיקום הנוכחי כדי לראות נסיעות שאפשר לאמת לידכם.
          </Text>
        ) : null}
        {exactTargetPending ? (
          <View style={{ alignItems: 'center', paddingVertical: 12, gap: 8 }}>
            <ActivityIndicator color={colors.primary} />
            <Text selectable style={{ color: colors.secondaryLabel, textAlign: 'right' }}>
              מאמתים את הנסיעה הפעילה מול לוח הזמנים הרשמי…
            </Text>
          </View>
        ) : null}
        {journeyPointId && !exactTargetPending && !requestedChoice && !explicitChoice ? (
          <View accessibilityRole="alert" style={{ backgroundColor: colors.amberSoft, borderRadius: 15, padding: 12, gap: 4 }}>
            <Text selectable style={{ color: colors.amber, fontFamily: fonts.black, textAlign: 'right' }}>
              {exactTargetFailed
                ? 'לא הצלחנו לטעון את הנסיעה הפעילה'
                : 'הנסיעה הפעילה אינה זמינה כרגע'}
            </Text>
            <Text selectable style={{ color: colors.label, fontSize: 12, lineHeight: 18, textAlign: 'right' }}>
              לא בחרנו נסיעה אחרת במקומה. אפשר לנסות שוב, לעדכן מיקום או לבחור במפורש אחת מהנסיעות שמופיעות כאן.
            </Text>
            {exactTargetFailed ? (
              <Pressable
                accessibilityRole="button"
                onPress={() => void journeyPoint.refetch()}
                style={{ alignSelf: 'flex-end', paddingVertical: 6, paddingHorizontal: 2 }}
              >
                <Text style={{ color: colors.amber, fontFamily: fonts.black }}>ניסיון נוסף</Text>
              </Pressable>
            ) : null}
          </View>
        ) : null}
        {displayedChoices.map(({ arrival }) => {
          const isSelected = arrival.id === selected?.arrival.id;
          const choiceCopy = reportJourneyChoiceCopy(arrival, isSelected);
          return (
            <View
              key={arrival.id}
              style={{
                borderWidth: isSelected ? 2 : 1,
                borderColor: isSelected ? colors.primary : colors.separator,
                borderRadius: 18,
                borderCurve: 'continuous',
                overflow: 'hidden',
                paddingHorizontal: 12,
              }}
            >
              <ArrivalRow arrival={arrival as Arrival} />
              <Pressable
                accessibilityRole="button"
                accessibilityLabel={choiceCopy.accessibilityLabel}
                accessibilityState={{ disabled: evidenceBusy, selected: isSelected }}
                disabled={evidenceBusy}
                onPress={() => {
                  setSelection({ context: selectionContext, arrivalId: arrival.id });
                  setLocalFeedback(undefined);
                  setConfirmationFeedback(undefined);
                  mutation.reset();
                  confirmationMutation.reset();
                }}
                style={({ pressed }) => ({
                  alignItems: 'center',
                  backgroundColor: isSelected ? colors.primarySoft : colors.elevated,
                  borderTopColor: isSelected ? colors.primary : colors.separator,
                  borderTopWidth: 1,
                  justifyContent: 'center',
                  minHeight: 44,
                  opacity: evidenceBusy ? 0.55 : pressed ? 0.72 : 1,
                  paddingHorizontal: 10,
                  paddingVertical: 8,
                })}
              >
                <Text style={{ color: isSelected ? colors.primary : colors.label, fontSize: 12, fontFamily: fonts.black, textAlign: 'center' }}>
                  {choiceCopy.visibleLabel}
                </Text>
              </Pressable>
            </View>
          );
        })}
      </SectionCard>

      <SectionCard
        title="מה דיווחו נוסעים אחרים?"
        eyebrow={focusReportId
          ? 'הדיווח שבחרתם מופיע ראשון · המיקום ייבדק רק אחרי תגובתכם'
          : 'רק דיווחים פעילים על הנסיעה שנבחרה'}
      >
        {activeReports.isFetching && !activeReports.data ? (
          <ActivityIndicator color={colors.primary} />
        ) : null}
        {displayedActiveReports.map((report) => (
          <ActiveReportCard
            key={report.id}
            report={report}
            disabled={evidenceBusy}
            pending={evidenceAction?.kind === 'confirmation' && evidenceAction.reportId === report.id}
            onRespond={(agrees) => void confirmActiveReport(report, agrees)}
          />
        ))}
        {selected && !online ? (
          <Text selectable style={{ color: colors.secondaryLabel, textAlign: 'right', lineHeight: 20 }}>
            כדי לראות ולאמת דיווחים של נוסעים אחרים, צריך להתחבר לאינטרנט.
          </Text>
        ) : null}
        {selected && activeReports.data && !displayedActiveReports.length ? (
          <Text selectable style={{ color: colors.secondaryLabel, textAlign: 'right', lineHeight: 20 }}>
            אין כרגע דיווח פעיל של נוסע אחר על הנסיעה הזו. דיווח עצמי לעולם לא מוצג לך לאישור.
          </Text>
        ) : null}
        {!selected ? (
          <Text selectable style={{ color: colors.secondaryLabel, textAlign: 'right' }}>
            בחרו נסיעה כדי לראות אם נוסעים אחרים דיווחו עליה.
          </Text>
        ) : null}
        {activeReports.error ? (
          <ReportFeedbackCard feedback={activeReportsLoadFeedback(activeReports.error)} />
        ) : null}
        {confirmationFeedback ? (
          <ReportFeedbackCard
            feedback={confirmationFeedback}
            onOpenSettings={confirmationFeedback.action === 'open_settings'
              ? () => void Linking.openSettings()
              : undefined}
          />
        ) : null}
      </SectionCard>

      <SectionCard
        title="מה ראיתם?"
        eyebrow={requestedReportType
          ? `נבחר מראש: ${reportCopy[requestedReportType].label} · אפשר לשנות לפני השליחה`
          : undefined}
      >
        <View
          accessibilityLabel="סוג הדיווח"
          accessibilityRole="radiogroup"
          style={{ flexDirection: 'row-reverse', flexWrap: 'wrap', gap: 9 }}
        >
          {reportTypes.map((type) => {
            const active = type === selectedType;
            return (
              <Pressable
                key={type}
                accessibilityRole="radio"
                aria-checked={active}
                accessibilityState={{ checked: active, disabled: submissionLocked || evidenceBusy }}
                disabled={submissionLocked || evidenceBusy}
                onPress={() => {
                  setReportTypeSelection({ context: reportTypeContext, type });
                  setLocalFeedback(undefined);
                  if (!mutation.data?.accepted) mutation.reset();
                }}
                style={({ pressed }) => ({
                  width: '48%',
                  minHeight: 78,
                  padding: 12,
                  borderRadius: 17,
                  borderCurve: 'continuous',
                  borderWidth: active ? 2 : 1,
                  borderColor: active ? colors.primary : colors.separator,
                  backgroundColor: active ? colors.primarySoft : colors.elevated,
                  opacity: submissionLocked || evidenceBusy ? 0.58 : pressed ? 0.8 : 1,
                  gap: 5,
                })}>
                <Text selectable style={{ color: active ? colors.primary : colors.label, fontFamily: fonts.bold, textAlign: 'right' }}>
                  {reportCopy[type].label}
                </Text>
                <Text selectable style={{ color: colors.secondaryLabel, fontSize: 11, lineHeight: 15, textAlign: 'right' }}>
                  {reportCopy[type].helper}
                </Text>
              </Pressable>
            );
          })}
        </View>
        <PrimaryButton disabled={!selected || !online || submissionLocked || evidenceBusy} onPress={() => void submit()}>
          {evidenceAction?.kind === 'submit' || mutation.isPending
            ? 'בודקים מיקום…'
            : submissionLocked ? 'הדיווח לנסיעה הזו כבר נרשם' : 'שליחת דיווח'}
        </PrimaryButton>
        {!online ? (
          <Text selectable style={{ color: colors.amber, fontFamily: fonts.bold, textAlign: 'right' }}>
            דיווחים אינם נשמרים בתור ללא חיבור, כדי שלא יגיעו מאוחר וייראו כאירוע נוכחי.
          </Text>
        ) : null}
        {evidenceAction?.kind === 'submit' || mutation.isPending
          ? <ActivityIndicator color={colors.primary} />
          : null}
        {localFeedback ? (
          <ReportFeedbackCard
            feedback={localFeedback}
            onOpenSettings={localFeedback.action === 'open_settings'
              ? () => void Linking.openSettings()
              : undefined}
          />
        ) : null}
        {mutation.data ? (
          <ReportFeedbackCard feedback={{
            title: mutation.data.accepted ? 'הדיווח התקבל' : 'הדיווח לא נקלט',
            detail: mutation.data.message,
            tone: mutation.data.accepted ? 'success' : 'error',
          }} />
        ) : null}
        {apiFeedback ? <ReportFeedbackCard feedback={apiFeedback} /> : null}
      </SectionCard>
    </ScrollView>
  );
}

function ReportFeedbackCard({
  feedback,
  onOpenSettings,
}: {
  feedback: ReportFeedback;
  onOpenSettings?: () => void;
}) {
  const tone = feedback.tone === 'success'
    ? { background: colors.primarySoft, foreground: colors.primary }
    : feedback.tone === 'warning'
      ? { background: colors.amberSoft, foreground: colors.amber }
      : { background: colors.redSoft, foreground: colors.red };
  return (
    <View accessibilityRole="alert" style={{ backgroundColor: tone.background, borderRadius: 16, gap: 5, padding: 13 }}>
      <Text selectable style={{ color: tone.foreground, fontFamily: fonts.black, textAlign: 'right' }}>
        {feedback.title}
      </Text>
      <Text selectable style={{ color: colors.label, lineHeight: 20, textAlign: 'right' }}>
        {feedback.detail}
      </Text>
      {onOpenSettings ? (
        <Pressable
          accessibilityRole="button"
          onPress={onOpenSettings}
          style={{ alignSelf: 'flex-end', justifyContent: 'center', minHeight: 44, paddingHorizontal: 2 }}
        >
          <Text style={{ color: tone.foreground, fontFamily: fonts.black }}>פתיחת הגדרות המכשיר</Text>
        </Pressable>
      ) : null}
    </View>
  );
}
