import type { ConfigContext, ExpoConfig } from 'expo/config';

export default ({ config }: ConfigContext): ExpoConfig => {
  const mapOptions: Record<string, string> = {};
  if (process.env.GOOGLE_MAPS_ANDROID_API_KEY) {
    mapOptions.androidGoogleMapsApiKey = process.env.GOOGLE_MAPS_ANDROID_API_KEY;
  }
  if (process.env.GOOGLE_MAPS_IOS_API_KEY) {
    mapOptions.iosGoogleMapsApiKey = process.env.GOOGLE_MAPS_IOS_API_KEY;
  }

  const mapPlugin: NonNullable<ExpoConfig['plugins']>[number] = Object.keys(mapOptions).length
    ? ['react-native-maps', mapOptions]
    : 'react-native-maps';

  return {
    ...config,
    name: config.name ?? 'דרך',
    slug: config.slug ?? 'derech-israel-transit',
    plugins: [...(config.plugins ?? []), mapPlugin],
  };
};
