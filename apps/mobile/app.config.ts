import type { ConfigContext, ExpoConfig } from 'expo/config';

export default ({ config }: ConfigContext): ExpoConfig => {
  const buildProfile = process.env.EAS_BUILD_PROFILE?.trim();
  const nativeBuild = ['development', 'preview', 'production'].includes(buildProfile ?? '');
  const apiUrl = process.env.EXPO_PUBLIC_API_URL?.trim();
  const projectId = resolveProjectId(config);
  if (nativeBuild) {
    requireBuildValue('EXPO_PUBLIC_API_URL', apiUrl);
    requireBuildValue('GOOGLE_MAPS_ANDROID_API_KEY', process.env.GOOGLE_MAPS_ANDROID_API_KEY);
    requireBuildValue('GOOGLE_MAPS_IOS_API_KEY', process.env.GOOGLE_MAPS_IOS_API_KEY);
    requireBuildValue(
      'EXPO_PUBLIC_GOOGLE_CLOUD_PROJECT_NUMBER',
      process.env.EXPO_PUBLIC_GOOGLE_CLOUD_PROJECT_NUMBER,
    );
    requireBuildValue('EAS project ID', projectId);
    if (
      !/^\d{6,20}$/.test(process.env.EXPO_PUBLIC_GOOGLE_CLOUD_PROJECT_NUMBER?.trim() ?? '')
    ) {
      throw new Error('EXPO_PUBLIC_GOOGLE_CLOUD_PROJECT_NUMBER must be numeric');
    }
    validateApiUrl(apiUrl ?? '', buildProfile === 'production' || buildProfile === 'preview');
  }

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
  if (nativeBuild) {
    if (!appAttestEnabled) {
      throw new Error('EXPO_PUBLIC_APP_ATTEST_ENABLED must be true for an EAS native build');
    }
    const expectedEnvironment = buildProfile === 'production' ? 'production' : 'development';
    if (appAttestEnvironment !== expectedEnvironment) {
      throw new Error(
        `APP_ATTEST_ENVIRONMENT must be ${expectedEnvironment} for the ${buildProfile} profile`,
      );
    }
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
    extra: projectId
      ? {
          ...(config.extra ?? {}),
          eas: {
            ...readEasExtra(config),
            projectId,
          },
        }
      : config.extra,
    plugins: [...(config.plugins ?? []), mapPlugin],
  };
};

function requireBuildValue(name: string, value: string | undefined) {
  if (!value?.trim()) {
    throw new Error(`${name} is required for an EAS native build`);
  }
}

function validateApiUrl(value: string, requireHttps: boolean) {
  let url: URL;
  try {
    url = new URL(value);
  } catch {
    throw new Error('EXPO_PUBLIC_API_URL must be an absolute URL');
  }
  if (!['http:', 'https:'].includes(url.protocol) || (requireHttps && url.protocol !== 'https:')) {
    throw new Error(
      requireHttps
        ? 'EXPO_PUBLIC_API_URL must use HTTPS for preview and production builds'
        : 'EXPO_PUBLIC_API_URL must use HTTP or HTTPS',
    );
  }
}

function resolveProjectId(config: Partial<ExpoConfig>) {
  return (
    process.env.EXPO_PUBLIC_EAS_PROJECT_ID?.trim()
    || process.env.EAS_BUILD_PROJECT_ID?.trim()
    || readEasExtra(config).projectId
  );
}

function readEasExtra(config: Partial<ExpoConfig>): { projectId?: string } {
  const eas = config.extra?.eas;
  return eas && typeof eas === 'object' ? (eas as { projectId?: string }) : {};
}
