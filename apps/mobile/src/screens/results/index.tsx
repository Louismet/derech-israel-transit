import type { Coordinate } from '@derech/contracts';
import { router, useLocalSearchParams } from 'expo-router';
import { ScrollView, Text, View } from 'react-native';

import { OfflineDataNotice } from '@/components/offline-data-notice';
import { ErrorState, LoadingState } from '@/components/screen-state';
import { RouteCard } from '@/components/route-card';
import { useOnlineStatus } from '@/hooks/use-connectivity';
import { defaultCoordinate, usePlan } from '@/hooks/use-transit-data';
import { colors } from '@/theme/colors';

export function ResultsScreen() {
  const params = useLocalSearchParams<{
    originLat?: string;
    originLon?: string;
    destinationLat?: string;
    destinationLon?: string;
    originLabel?: string;
    destinationLabel?: string;
  }>();
  const online = useOnlineStatus();
  const origin: Coordinate = coordinateFromParams(params.originLat, params.originLon, defaultCoordinate);
  const destination: Coordinate = coordinateFromParams(
    params.destinationLat,
    params.destinationLon,
    { latitude: 32.0542, longitude: 34.7519 },
  );
  const query = usePlan({
    origin,
    destination,
    accessible: false,
    maxWalkingMeters: 1200,
  });
  return (
    <ScrollView contentInsetAdjustmentBehavior="automatic" contentContainerStyle={{ padding: 18, paddingBottom: 40, gap: 16 }}>
      <View style={{ gap: 5 }}>
        <Text selectable style={{ color: colors.label, fontSize: 21, fontWeight: '800', textAlign: 'right' }}>
          {params.originLabel ?? 'המיקום שלי'} ← {params.destinationLabel ?? 'יפו העתיקה'}
        </Text>
        <Text selectable style={{ color: colors.secondaryLabel, textAlign: 'right' }}>עכשיו · אוטובוס, רכבת קלה והליכה</Text>
      </View>
      <OfflineDataNotice online={online} updatedAt={query.dataUpdatedAt || undefined} />
      {query.isLoading ? <LoadingState label="מחשבים מסלולים והחלפות…" /> : null}
      {query.error && !query.data ? <ErrorState message={query.error.message} retry={() => void query.refetch()} /> : null}
      {query.data?.itineraries.map((itinerary) => (
        <RouteCard
          key={itinerary.id}
          itinerary={itinerary}
          onPress={() => router.push({
            pathname: '/active-trip',
            params: {
              id: itinerary.id,
              originLat: String(origin.latitude),
              originLon: String(origin.longitude),
              destinationLat: String(destination.latitude),
              destinationLon: String(destination.longitude),
            },
          })}
        />
      ))}
      <View style={{ backgroundColor: colors.amberSoft, borderRadius: 18, borderCurve: 'continuous', padding: 15, gap: 5 }}>
        <Text selectable style={{ color: colors.amber, fontWeight: '800', textAlign: 'right' }}>למה יש מסלול “מומלץ”?</Text>
        <Text selectable style={{ color: colors.label, lineHeight: 20, textAlign: 'right' }}>
          הוא מאזן זמן, הליכה, החלפות ואמינות. תחזיות היסטוריות לא משפיעות על הדירוג לפני שהן עוברות בדיקות דיוק.
        </Text>
      </View>
    </ScrollView>
  );
}

function coordinateFromParams(
  latitude: string | undefined,
  longitude: string | undefined,
  fallback: Coordinate,
): Coordinate {
  const parsedLatitude = Number(latitude);
  const parsedLongitude = Number(longitude);
  if (!Number.isFinite(parsedLatitude) || !Number.isFinite(parsedLongitude)) return fallback;
  return { latitude: parsedLatitude, longitude: parsedLongitude };
}
