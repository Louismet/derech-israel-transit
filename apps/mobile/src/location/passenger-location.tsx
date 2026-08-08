import type { Coordinate } from '@derech/contracts';
import * as Location from 'expo-location';
import { createContext, type PropsWithChildren, useContext, useState } from 'react';

import { api } from '@/api/client';

export const DEFAULT_FIXTURE_COORDINATE: Coordinate = { latitude: 32.0835, longitude: 34.7970 };

interface PassengerLocationValue {
  coordinate?: Coordinate;
  accuracyMeters?: number;
  locating: boolean;
  message?: string;
  locate: () => Promise<PassengerLocationResult>;
}

export type PassengerLocationFailureReason = 'permission_denied' | 'permission_blocked' | 'unavailable';

export type PassengerLocationResult =
  | { ok: true; coordinate: Coordinate; accuracyMeters: number }
  | { ok: false; reason: PassengerLocationFailureReason };

const PassengerLocationContext = createContext<PassengerLocationValue | null>(null);

export function PassengerLocationProvider({ children }: PropsWithChildren) {
  const [coordinate, setCoordinate] = useState<Coordinate | undefined>(
    api.localFixtureMode ? DEFAULT_FIXTURE_COORDINATE : undefined,
  );
  const [accuracyMeters, setAccuracyMeters] = useState<number | undefined>(
    api.localFixtureMode ? 20 : undefined,
  );
  const [locating, setLocating] = useState(false);
  const [message, setMessage] = useState<string>();

  async function locate(): Promise<PassengerLocationResult> {
    if (api.localFixtureMode) {
      setCoordinate(DEFAULT_FIXTURE_COORDINATE);
      setAccuracyMeters(20);
      setMessage('מיקום הדגמה פעיל');
      return { ok: true, coordinate: DEFAULT_FIXTURE_COORDINATE, accuracyMeters: 20 };
    }
    setLocating(true);
    setMessage(undefined);
    try {
      const permission = await Location.requestForegroundPermissionsAsync();
      if (!permission.granted) {
        const blocked = !permission.canAskAgain;
        setMessage(blocked
          ? 'הרשאת המיקום חסומה בהגדרות המכשיר'
          : 'נדרשת הרשאת מיקום בזמן השימוש כדי למצוא תחנות לידך');
        return { ok: false, reason: blocked ? 'permission_blocked' : 'permission_denied' };
      }
      const current = await Location.getCurrentPositionAsync({ accuracy: Location.Accuracy.High });
      const next = {
        latitude: current.coords.latitude,
        longitude: current.coords.longitude,
      };
      const nextAccuracy = current.coords.accuracy ?? 500;
      setCoordinate(next);
      setAccuracyMeters(nextAccuracy);
      setMessage('המיקום עודכן ואינו נשמר כהיסטוריה');
      return { ok: true, coordinate: next, accuracyMeters: nextAccuracy };
    } catch {
      setMessage('לא ניתן לקבל מיקום מדויק כרגע');
      return { ok: false, reason: 'unavailable' };
    } finally {
      setLocating(false);
    }
  }

  return (
    <PassengerLocationContext.Provider value={{ coordinate, accuracyMeters, locating, message, locate }}>
      {children}
    </PassengerLocationContext.Provider>
  );
}

export function usePassengerLocation() {
  const value = useContext(PassengerLocationContext);
  if (!value) throw new Error('PassengerLocationProvider is missing');
  return value;
}
