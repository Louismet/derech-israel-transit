import type { Coordinate } from '@derech/contracts';
import * as Location from 'expo-location';
import { useEffect, useRef, useState } from 'react';
import { Platform } from 'react-native';

import {
  shouldSuggestWalkingTurn,
  updateWalkingTurnProximity,
  walkingTurnTargetKey,
  type WalkingTurnProximityState,
} from '@/navigation/walking-turn-proximity';
import { distanceToPathMeters } from '@/utils/geo';

interface JourneyPosition {
  coordinate: Coordinate;
  accuracyMeters: number;
  observedAt: number;
}

interface DeviationState {
  pathKey: string;
  consecutiveSamples: number;
  distanceMeters?: number;
}

function keyForPath(path?: Coordinate[]) {
  if (!path?.length) return 'none';
  const first = path[0];
  const last = path[path.length - 1];
  return `${path.length}:${first.latitude}:${first.longitude}:${last.latitude}:${last.longitude}`;
}

export function useJourneyCompanion(path?: Coordinate[], turnTarget?: Coordinate) {
  const [position, setPosition] = useState<JourneyPosition>();
  const [status, setStatus] = useState<'idle' | 'requesting' | 'watching'>('idle');
  const [message, setMessage] = useState<string>();
  const [deviation, setDeviation] = useState<DeviationState>();
  const [turnProximity, setTurnProximity] = useState<WalkingTurnProximityState>();
  const subscription = useRef<Location.LocationSubscription | undefined>(undefined);
  const pathRef = useRef(path);
  const turnTargetRef = useRef(turnTarget);
  const pathKey = keyForPath(path);
  const turnTargetKey = walkingTurnTargetKey(turnTarget);

  useEffect(() => {
    pathRef.current = path;
  }, [path]);

  useEffect(() => {
    turnTargetRef.current = turnTarget;
  }, [turnTarget]);

  function acceptPosition(location: Location.LocationObject) {
    const coordinate = {
      latitude: location.coords.latitude,
      longitude: location.coords.longitude,
    };
    const accuracyMeters = location.coords.accuracy ?? 500;
    const activePath = pathRef.current;
    const activePathKey = keyForPath(activePath);
    const distance = distanceToPathMeters(coordinate, activePath);
    setPosition({
      coordinate,
      accuracyMeters,
      observedAt: location.timestamp,
    });
    setDeviation((previous) => ({
      pathKey: activePathKey,
      consecutiveSamples: accuracyMeters <= 100 && distance !== undefined && distance > 250
        ? previous?.pathKey === activePathKey ? previous.consecutiveSamples + 1 : 1
        : 0,
      distanceMeters: distance,
    }));
    setTurnProximity((previous) => updateWalkingTurnProximity(
      previous,
      turnTargetRef.current,
      { coordinate, accuracyMeters, observedAt: location.timestamp },
    ));
  }

  async function start() {
    if (Platform.OS === 'web') {
      setMessage('ליווי מיקום זמין באפליקציה המותקנת בטלפון');
      return;
    }
    setStatus('requesting');
    setMessage(undefined);
    const permission = await Location.requestForegroundPermissionsAsync();
    if (!permission.granted) {
      setStatus('idle');
      setMessage('ליווי הנסיעה דורש הרשאת מיקום בזמן השימוש בלבד');
      return;
    }
    try {
      acceptPosition(await Location.getCurrentPositionAsync({ accuracy: Location.Accuracy.High }));
      subscription.current?.remove();
      subscription.current = await Location.watchPositionAsync(
        {
          accuracy: Location.Accuracy.Balanced,
          timeInterval: 10_000,
          distanceInterval: 25,
        },
        acceptPosition,
      );
      setStatus('watching');
      setMessage('ליווי פעיל. המיקום נשאר בזיכרון ונמחק כשעוזבים את המסך.');
    } catch {
      setStatus('idle');
      setMessage('לא ניתן לקבל מיקום מדויק כרגע');
    }
  }

  function stop() {
    subscription.current?.remove();
    subscription.current = undefined;
    setPosition(undefined);
    setDeviation(undefined);
    setTurnProximity(undefined);
    setStatus('idle');
    setMessage('ליווי המיקום הופסק');
  }

  useEffect(() => () => subscription.current?.remove(), []);

  const currentDeviation = deviation?.pathKey === pathKey ? deviation : undefined;
  const currentTurnProximity = turnProximity?.targetKey === turnTargetKey
    ? turnProximity
    : undefined;
  return {
    position,
    status,
    message,
    start,
    stop,
    deviationDistanceMeters: currentDeviation?.distanceMeters,
    deviated: (currentDeviation?.consecutiveSamples ?? 0) >= 2,
    walkingTurnDistanceMeters: currentTurnProximity?.distanceMeters,
    nearWalkingTurn: shouldSuggestWalkingTurn(currentTurnProximity),
  };
}
