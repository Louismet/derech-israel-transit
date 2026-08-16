import type { Arrival } from '@derech/contracts';
import { useState } from 'react';
import { Pressable, View } from 'react-native';

import { Text } from '@/components/text';
import { createJourneyAlert } from '@/notifications/journey-alerts';
import { colors } from '@/theme/colors';
import { fonts } from '@/theme/type';

export function JourneyAlertButton({ arrival, online }: { arrival: Arrival; online: boolean }) {
  const [message, setMessage] = useState<string>();
  const [busy, setBusy] = useState(false);

  async function onPress() {
    if (!online) {
      setMessage('צריך חיבור לרשת כדי לשמור התראת נסיעה');
      return;
    }
    setBusy(true);
    try {
      const result = await createJourneyAlert(arrival);
      setMessage(result.message);
    } catch {
      setMessage('לא ניתן היה לשמור את ההתראה כרגע');
    } finally {
      setBusy(false);
    }
  }

  return (
    <View style={{ alignItems: 'flex-end', gap: 4, paddingBottom: 8 }}>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={`התראה חמש דקות לפני קו ${arrival.line}`}
        disabled={busy || !online}
        onPress={() => void onPress()}
        style={{ paddingVertical: 6, paddingHorizontal: 9 }}
      >
        <Text style={{ color: colors.primary, fontFamily: fonts.bold, fontSize: 12 }}>
          {busy ? 'שומרים…' : online ? 'התראה 5 דקות לפני' : 'התראה דורשת חיבור'}
        </Text>
      </Pressable>
      {message ? (
        <Text selectable style={{ color: colors.secondaryLabel, fontSize: 11, textAlign: 'right' }}>
          {message}
        </Text>
      ) : null}
    </View>
  );
}
