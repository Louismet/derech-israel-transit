import * as Speech from 'expo-speech';
import { useCallback, useEffect, useRef, useState } from 'react';
import { AppState, Pressable, View } from 'react-native';

import { PrimaryButton } from '@/components/primary-button';
import { Text } from '@/components/text';
import { preferredHebrewVoice, type JourneyVoiceInstruction } from '@/navigation/journey-voice-guidance';
import { colors } from '@/theme/colors';
import { fonts } from '@/theme/type';

interface JourneyVoiceGuidanceProps {
  enabled: boolean;
  instruction?: JourneyVoiceInstruction;
  setEnabled: (enabled: boolean) => void;
}

export function JourneyVoiceGuidance({ enabled, instruction, setEnabled }: JourneyVoiceGuidanceProps) {
  const [message, setMessage] = useState<string>();
  const [speaking, setSpeaking] = useState(false);
  const lastAutomaticallySpokenKey = useRef<string | undefined>(undefined);
  const requestId = useRef(0);
  const mounted = useRef(true);

  const stop = useCallback(async () => {
    requestId.current += 1;
    await Speech.stop();
    if (mounted.current) setSpeaking(false);
  }, []);

  const speak = useCallback(async (next: JourneyVoiceInstruction) => {
    const currentRequest = requestId.current + 1;
    requestId.current = currentRequest;
    setMessage(undefined);
    try {
      await Speech.stop();
      if (requestId.current !== currentRequest || AppState.currentState !== 'active') return;
      let voice: ReturnType<typeof preferredHebrewVoice>;
      try {
        voice = preferredHebrewVoice(await Speech.getAvailableVoicesAsync());
      } catch {
        // The language option still lets the system choose its default Hebrew voice.
      }
      if (requestId.current !== currentRequest || AppState.currentState !== 'active') return;
      Speech.speak(next.text, {
        language: 'he-IL',
        voice: voice?.identifier,
        rate: 0.92,
        pitch: 1,
        onStart: () => {
          if (mounted.current && requestId.current === currentRequest) setSpeaking(true);
        },
        onDone: () => {
          if (mounted.current && requestId.current === currentRequest) setSpeaking(false);
        },
        onStopped: () => {
          if (mounted.current && requestId.current === currentRequest) setSpeaking(false);
        },
        onError: () => {
          if (!mounted.current || requestId.current !== currentRequest) return;
          setSpeaking(false);
          setMessage('לא הצלחנו להשמיע קול עברי. בדקו שעוצמת הקול פעילה ושמותקן במכשיר קול בעברית.');
        },
      });
    } catch {
      if (!mounted.current || requestId.current !== currentRequest) return;
      setSpeaking(false);
      setMessage('לא הצלחנו להפעיל את מנגנון ההקראה במכשיר הזה.');
    }
  }, []);

  useEffect(() => {
    mounted.current = true;
    const subscription = AppState.addEventListener('change', (state) => {
      if (state !== 'active') void stop();
    });
    return () => {
      mounted.current = false;
      subscription.remove();
      void stop();
    };
  }, [stop]);

  useEffect(() => {
    if (!enabled || !instruction || AppState.currentState !== 'active') return;
    if (lastAutomaticallySpokenKey.current === instruction.key) return;
    lastAutomaticallySpokenKey.current = instruction.key;
    void speak(instruction);
  }, [enabled, instruction, speak]);

  async function disable() {
    await stop();
    setEnabled(false);
    setMessage('ההנחיות הקוליות הושתקו');
  }

  function enable() {
    lastAutomaticallySpokenKey.current = undefined;
    setMessage(undefined);
    setEnabled(true);
  }

  return (
    <View
      style={{
        backgroundColor: colors.blueSoft,
        borderColor: colors.blue,
        borderWidth: 1,
        borderRadius: 18,
        borderCurve: 'continuous',
        padding: 14,
        gap: 10,
      }}>
      <View style={{ flexDirection: 'row-reverse', alignItems: 'center', justifyContent: 'space-between', gap: 12 }}>
        <View style={{ flex: 1, gap: 3 }}>
          <Text selectable style={{ color: colors.blue, fontFamily: fonts.black, textAlign: 'right' }}>
            הנחיה קולית בעברית
          </Text>
          <Text selectable style={{ color: colors.secondaryLabel, fontSize: 12, lineHeight: 18, textAlign: 'right' }}>
            {enabled
              ? speaking ? 'ההנחיה מושמעת עכשיו' : 'תושמע אוטומטית כשהשלב משתנה'
              : 'כבויה — אפשר להפעיל כשהאפליקציה פתוחה'}
          </Text>
        </View>
        <View
          accessibilityLabel={enabled ? 'הנחיה קולית פעילה' : 'הנחיה קולית כבויה'}
          style={{
            width: 10,
            height: 10,
            borderRadius: 99,
            backgroundColor: enabled ? colors.primary : colors.separator,
          }}
        />
      </View>

      {enabled ? (
        <>
          <PrimaryButton secondary disabled={!instruction} onPress={() => instruction && void speak(instruction)}>
            {speaking ? 'השמעה מחדש' : 'השמעת ההנחיה שוב'}
          </PrimaryButton>
          <Pressable accessibilityRole="button" accessibilityLabel="השתקת ההנחיות הקוליות" onPress={() => void disable()} style={{ minHeight: 44, justifyContent: 'center' }}>
            <Text style={{ color: colors.blue, fontFamily: fonts.bold, textAlign: 'center' }}>השתקת ההנחיות</Text>
          </Pressable>
        </>
      ) : (
        <PrimaryButton secondary disabled={!instruction} onPress={enable}>
          הפעלת הנחיות קוליות
        </PrimaryButton>
      )}

      <Text selectable style={{ color: colors.secondaryLabel, fontSize: 11, lineHeight: 17, textAlign: 'right' }}>
        ההקראה פועלת בחזית בלבד, אינה משתמשת במיקרופון ואינה משנה את המסלול. ב־iPhone יש לבטל מצב שקט כדי לשמוע אותה.
      </Text>
      {message ? (
        <Text accessibilityRole="alert" selectable style={{ color: colors.blue, fontSize: 12, fontFamily: fonts.bold, lineHeight: 18, textAlign: 'right' }}>
          {message}
        </Text>
      ) : null}
    </View>
  );
}
