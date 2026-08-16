import { Pressable, View } from 'react-native';

import {
  type RuntimeDataEnvironment,
  useRuntimeDataEnvironment,
} from '@/api/data-environment';
import { ArrivalRow } from '@/components/arrival-row';
import { LoadingState } from '@/components/screen-state';
import { SectionCard } from '@/components/section-card';
import { Text } from '@/components/text';
import { arrivalWithoutLiveEvidence } from '@/hooks/use-connectivity';
import { useJourneyPoint } from '@/hooks/use-transit-data';
import { colors } from '@/theme/colors';
import { fonts } from '@/theme/type';

interface CurrentJourneyEvidenceProps {
  journeyPointId: string;
  online: boolean;
}

export function CurrentJourneyEvidence({
  journeyPointId,
  online,
}: CurrentJourneyEvidenceProps) {
  const dataEnvironment = useRuntimeDataEnvironment();
  const query = useJourneyPoint(journeyPointId);
  const arrival = query.data?.arrival;
  const eyebrow = journeyEvidenceEyebrow(dataEnvironment, online);

  return (
    <SectionCard title="מצב הנסיעה עכשיו" eyebrow={eyebrow}>
      <Text selectable style={{ color: colors.secondaryLabel, lineHeight: 21, textAlign: 'right' }}>
        העדכון הזה נפרד מהוראות המסלול. היעדר אות חי או דיווח נוסעים אינו הודעת ביטול.
      </Text>

      {query.isLoading && !arrival && online ? (
        <LoadingState label="בודקים את הנסיעה מול המקורות העדכניים…" />
      ) : null}

      {!arrival && (!online || query.isError) ? (
        <View accessibilityRole="alert" style={{ backgroundColor: colors.amberSoft, borderRadius: 14, gap: 6, padding: 12 }}>
          <Text selectable style={{ color: colors.amber, fontFamily: fonts.black, textAlign: 'right' }}>
            אין כרגע עדכון מאומת לקטע הזה
          </Text>
          <Text selectable style={{ color: colors.label, lineHeight: 20, textAlign: 'right' }}>
            {online
              ? 'לא הצלחנו לרענן את המקור. הוראות המסלול נשארו זמינות, אך אין להסיק שהנסיעה בוטלה.'
              : 'לא נמצא במכשיר עותק עדכני. התחברו לרשת כדי לבדוק מידע רשמי ועדויות נוסעים.'}
          </Text>
          {online ? (
            <Pressable
              accessibilityRole="button"
              onPress={() => void query.refetch()}
              style={{ alignSelf: 'flex-end', paddingHorizontal: 4, paddingVertical: 7 }}
            >
              <Text style={{ color: colors.primary, fontFamily: fonts.black }}>ניסיון עדכון נוסף</Text>
            </Pressable>
          ) : null}
        </View>
      ) : null}

      {arrival ? (
        <ArrivalRow arrival={arrivalWithoutLiveEvidence(arrival, online)} />
      ) : null}

      {arrival && query.isFetching && online ? (
        <Text accessibilityLiveRegion="polite" selectable style={{ color: colors.primary, fontSize: 11, fontFamily: fonts.bold, textAlign: 'right' }}>
          בודקים אם התקבל עדכון חדש…
        </Text>
      ) : null}
    </SectionCard>
  );
}

function journeyEvidenceEyebrow(
  environment: RuntimeDataEnvironment,
  online: boolean,
) {
  if (environment === 'local_demo') return 'תצוגת הדגמה של מקור ועדות נוסעים';
  if (environment === 'server_demo') return 'שרת הדגמה — לא מידע רשמי פעיל';
  if (environment === 'server_unknown') return 'מקור השרת עדיין לא אומת';
  return online ? 'נבדק מחדש כל 30 שניות' : 'עותק שמור — ללא אימות חי';
}
