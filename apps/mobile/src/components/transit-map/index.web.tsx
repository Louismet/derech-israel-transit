import { View } from 'react-native';

import { Text } from '@/components/text';
import type { TransitMapProps } from '@/components/transit-map.types';
import { colors } from '@/theme/colors';
import { fonts } from '@/theme/type';

export function TransitMap({
  height = 185,
  overlayTitle,
  overlayDetail,
  markers = [],
  accessibilityLabel = 'תצוגת מפה מקדימה. המפה המלאה זמינה באפליקציה לטלפון',
}: TransitMapProps) {
  const markerPositions = webMarkerPositions(markers);
  return (
    <View
      accessibilityLabel={accessibilityLabel}
      style={{ height, borderRadius: 24, borderCurve: 'continuous', overflow: 'hidden', backgroundColor: '#DDE5DC', position: 'relative' }}
    >
      <View style={{ position: 'absolute', width: 380, height: 12, backgroundColor: '#F6F2E8', top: 70, left: -45, transform: [{ rotate: '-14deg' }] }} />
      <View style={{ position: 'absolute', width: 310, height: 8, backgroundColor: colors.primary, top: 88, left: 28, transform: [{ rotate: '-14deg' }] }} />
      <View style={{ position: 'absolute', width: 22, height: 22, borderRadius: 99, backgroundColor: colors.white, borderWidth: 6, borderColor: colors.red, top: 65, left: 165 }} />
      <View style={{ position: 'absolute', top: 12, left: 12, backgroundColor: 'rgba(255,255,255,0.88)', borderRadius: 12, paddingHorizontal: 9, paddingVertical: 6 }}>
        <Text selectable style={{ color: colors.secondaryLabel, fontSize: 11, fontFamily: fonts.bold }}>המפה המלאה זמינה בטלפון</Text>
      </View>
      {markerPositions.map(({ marker, left, top }) => (
        <View
          key={marker.id}
          accessibilityLabel={`${marker.title}${marker.description ? `, ${marker.description}` : ''}`}
          style={{
            position: 'absolute',
            left,
            top,
            width: 20,
            height: 20,
            marginLeft: -10,
            marginTop: -10,
            borderRadius: 999,
            borderWidth: 4,
            borderColor: colors.white,
            backgroundColor: marker.color ?? colors.amber,
          }}
        />
      ))}
      {overlayTitle ? (
        <View style={{ position: 'absolute', bottom: 14, right: 14, left: 14, backgroundColor: 'rgba(255,255,255,0.94)', borderRadius: 17, padding: 13, gap: 3 }}>
          <Text selectable style={{ color: colors.label, fontFamily: fonts.black, fontSize: 17, textAlign: 'right' }}>{overlayTitle}</Text>
          {overlayDetail ? <Text selectable style={{ color: colors.secondaryLabel, textAlign: 'right' }}>{overlayDetail}</Text> : null}
        </View>
      ) : null}
    </View>
  );
}

function webMarkerPositions(markers: NonNullable<TransitMapProps['markers']>) {
  if (!markers.length) return [];
  const latitudes = markers.map((marker) => marker.coordinate.latitude);
  const longitudes = markers.map((marker) => marker.coordinate.longitude);
  const minimumLatitude = Math.min(...latitudes);
  const maximumLatitude = Math.max(...latitudes);
  const minimumLongitude = Math.min(...longitudes);
  const maximumLongitude = Math.max(...longitudes);
  const latitudeRange = maximumLatitude - minimumLatitude;
  const longitudeRange = maximumLongitude - minimumLongitude;
  return markers.map((marker) => ({
    marker,
    left: `${longitudeRange
      ? 12 + ((marker.coordinate.longitude - minimumLongitude) / longitudeRange) * 76
      : 50}%` as `${number}%`,
    top: `${latitudeRange
      ? 18 + ((maximumLatitude - marker.coordinate.latitude) / latitudeRange) * 54
      : 45}%` as `${number}%`,
  }));
}
