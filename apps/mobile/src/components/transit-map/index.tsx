import type { Coordinate } from '@derech/contracts';
import { useEffect, useMemo, useRef } from 'react';
import { View } from 'react-native';
import MapView, { Marker, Polyline, PROVIDER_GOOGLE } from 'react-native-maps';

import { Text } from '@/components/text';
import type { TransitMapProps } from '@/components/transit-map.types';
import { colors } from '@/theme/colors';
import { fonts } from '@/theme/type';

const israelCenter: Coordinate = { latitude: 31.7683, longitude: 35.2137 };
const noMarkers: NonNullable<TransitMapProps['markers']> = [];

export function TransitMap({
  origin,
  destination,
  passenger,
  geometry = [],
  routeColor = colors.primary,
  height = 185,
  overlayTitle,
  overlayDetail,
  markers = noMarkers,
  accessibilityLabel = 'מפת המסלול של Google',
}: TransitMapProps) {
  const map = useRef<MapView>(null);
  const visibleCoordinates = useMemo(
    () => uniqueCoordinates([
      ...geometry,
      ...(origin ? [origin] : []),
      ...(destination ? [destination] : []),
      ...(passenger ? [passenger] : []),
      ...markers.map((marker) => marker.coordinate),
    ]),
    [destination, geometry, markers, origin, passenger],
  );

  useEffect(() => {
    if (!visibleCoordinates.length) return;
    const timer = setTimeout(() => {
      positionMap(map.current, visibleCoordinates, Boolean(overlayTitle));
    }, 180);
    return () => clearTimeout(timer);
  }, [overlayTitle, visibleCoordinates]);

  const initialCoordinate = visibleCoordinates[0] ?? israelCenter;

  return (
    <View
      accessibilityLabel={accessibilityLabel}
      style={{ height, borderRadius: 24, borderCurve: 'continuous', overflow: 'hidden', backgroundColor: '#DDE5DC' }}
    >
      <MapView
        ref={map}
        provider={PROVIDER_GOOGLE}
        style={{ flex: 1 }}
        initialRegion={{ ...initialCoordinate, latitudeDelta: visibleCoordinates.length ? 0.035 : 4.8, longitudeDelta: visibleCoordinates.length ? 0.035 : 4.8 }}
        mapType="standard"
        toolbarEnabled={false}
        showsCompass={false}
        showsMyLocationButton={false}
        onMapReady={() => {
          positionMap(map.current, visibleCoordinates, Boolean(overlayTitle));
        }}
      >
        {geometry.length > 1 ? (
          <Polyline coordinates={geometry} strokeColor={routeColor} strokeWidth={6} lineCap="round" lineJoin="round" />
        ) : null}
        {origin ? <Marker coordinate={origin} title="נקודת מוצא" pinColor={colors.primary} /> : null}
        {destination ? <Marker coordinate={destination} title="יעד" pinColor={colors.red} /> : null}
        {passenger ? <Marker coordinate={passenger} title="המיקום שלי" pinColor={colors.blue} /> : null}
        {markers.map((marker) => (
          <Marker
            key={marker.id}
            coordinate={marker.coordinate}
            title={marker.title}
            description={marker.description}
            pinColor={marker.color ?? colors.amber}
          />
        ))}
      </MapView>
      {overlayTitle ? (
        <View
          pointerEvents="none"
          style={{ position: 'absolute', bottom: 14, right: 14, left: 14, backgroundColor: 'rgba(255,255,255,0.94)', borderRadius: 17, padding: 13, gap: 3 }}
        >
          <Text selectable style={{ color: colors.label, fontFamily: fonts.black, fontSize: 17, textAlign: 'right' }}>{overlayTitle}</Text>
          {overlayDetail ? <Text selectable style={{ color: colors.secondaryLabel, textAlign: 'right' }}>{overlayDetail}</Text> : null}
        </View>
      ) : null}
    </View>
  );
}

function positionMap(map: MapView | null, coordinates: Coordinate[], hasOverlay: boolean) {
  if (!map || !coordinates.length) return;
  if (coordinates.length === 1) {
    map.animateToRegion({ ...coordinates[0], latitudeDelta: 0.025, longitudeDelta: 0.025 }, 250);
    return;
  }
  map.fitToCoordinates(coordinates, {
    animated: false,
    edgePadding: { top: 46, right: 34, bottom: hasOverlay ? 98 : 46, left: 34 },
  });
}

function uniqueCoordinates(coordinates: Coordinate[]) {
  const seen = new Set<string>();
  return coordinates.filter((coordinate) => {
    const key = `${coordinate.latitude.toFixed(6)}:${coordinate.longitude.toFixed(6)}`;
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}
