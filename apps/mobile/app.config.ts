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
  const appAttestEnabled = process.env.EXPO_PUBLIC_APP_ATTEST_ENABLED === 'true';
  const appAttestEnvironment = process.env.APP_ATTEST_ENVIRONMENT ?? 'development';
  if (!['development', 'production'].includes(appAttestEnvironment)) {
    throw new Error('APP_ATTEST_ENVIRONMENT must be development or production');
  }
  const ios = {
    ...config.ios,
    entitlements: {
      ...(config.ios?.entitlements ?? {}),
      ...(appAttestEnabled
        ? {
            'com.apple.developer.devicecheck.appattest-environment': appAttestEnvironment,
          }
        : {}),
    },
  };

  return {
    ...config,
    name: config.name ?? 'דרך',
    slug: config.slug ?? 'derech-israel-transit',
    ios,
    plugins: [...(config.plugins ?? []), mapPlugin],
  };
};
