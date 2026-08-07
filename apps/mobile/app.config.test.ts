import type { ConfigContext, ExpoConfig } from 'expo/config';
import { afterEach, describe, expect, it, vi } from 'vitest';

import createConfig from './app.config';
import eas from './eas.json';

const baseConfig: ExpoConfig = {
  name: 'דרך',
  slug: 'derech-israel-transit',
  ios: { bundleIdentifier: 'il.derech.transit' },
  android: { package: 'il.derech.transit' },
};

afterEach(() => {
  vi.unstubAllEnvs();
});

describe('native build configuration', () => {
  it('keeps isolated development, preview and production EAS profiles', () => {
    expect(Object.keys(eas.build).sort()).toEqual(['development', 'preview', 'production']);
    expect(eas.build.development).toMatchObject({
      developmentClient: true,
      distribution: 'internal',
      environment: 'development',
    });
    expect(eas.build.preview).toMatchObject({
      distribution: 'internal',
      environment: 'preview',
      env: {
        APP_ATTEST_ENVIRONMENT: 'development',
        EXPO_PUBLIC_APP_ATTEST_ENABLED: 'true',
      },
      android: { buildType: 'apk' },
    });
    expect(eas.build.production).toMatchObject({
      environment: 'production',
      autoIncrement: true,
      env: {
        APP_ATTEST_ENVIRONMENT: 'production',
        EXPO_PUBLIC_APP_ATTEST_ENABLED: 'true',
      },
    });
  });

  it('keeps fixture and web review available without native credentials', () => {
    const config = resolveConfig();

    expect(config.plugins).toContain('react-native-maps');
    expect(config.extra).toBeUndefined();
  });

  it('fails a production build before creating a binary with missing credentials', () => {
    vi.stubEnv('EAS_BUILD_PROFILE', 'production');

    expect(() => resolveConfig()).toThrow(/EXPO_PUBLIC_API_URL/);
  });

  it('binds restricted map keys, project identity and production App Attest', () => {
    setCompleteBuildEnvironment('production');

    const config = resolveConfig();
    const mapPlugin = config.plugins?.find(
      (plugin) => Array.isArray(plugin) && plugin[0] === 'react-native-maps',
    );

    expect(mapPlugin).toEqual([
      'react-native-maps',
      {
        androidGoogleMapsApiKey: 'android-restricted-key',
        iosGoogleMapsApiKey: 'ios-restricted-key',
      },
    ]);
    expect(config.extra?.eas).toEqual({ projectId: 'project-uuid' });
    expect(config.ios?.entitlements).toMatchObject({
      'com.apple.developer.devicecheck.appattest-environment': 'production',
    });
  });

  it('rejects insecure preview API endpoints and malformed project numbers', () => {
    setCompleteBuildEnvironment('preview');
    vi.stubEnv('EXPO_PUBLIC_API_URL', 'http://preview.example.test');
    expect(() => resolveConfig()).toThrow(/HTTPS/);

    vi.stubEnv('EXPO_PUBLIC_API_URL', 'https://preview.example.test');
    vi.stubEnv('EXPO_PUBLIC_GOOGLE_CLOUD_PROJECT_NUMBER', 'not-a-number');
    expect(() => resolveConfig()).toThrow(/must be numeric/);
  });

  it('rejects an App Attest environment that does not match the build profile', () => {
    setCompleteBuildEnvironment('production');
    vi.stubEnv('APP_ATTEST_ENVIRONMENT', 'development');

    expect(() => resolveConfig()).toThrow(/must be production/);
  });
});

function setCompleteBuildEnvironment(profile: 'preview' | 'production') {
  vi.stubEnv('EAS_BUILD_PROFILE', profile);
  vi.stubEnv('EXPO_PUBLIC_API_URL', `https://${profile}.example.test`);
  vi.stubEnv('GOOGLE_MAPS_ANDROID_API_KEY', 'android-restricted-key');
  vi.stubEnv('GOOGLE_MAPS_IOS_API_KEY', 'ios-restricted-key');
  vi.stubEnv('EXPO_PUBLIC_GOOGLE_CLOUD_PROJECT_NUMBER', '123456789012');
  vi.stubEnv('EAS_BUILD_PROJECT_ID', 'project-uuid');
  vi.stubEnv('EXPO_PUBLIC_APP_ATTEST_ENABLED', 'true');
  vi.stubEnv('APP_ATTEST_ENVIRONMENT', profile === 'production' ? 'production' : 'development');
}

function resolveConfig() {
  return createConfig({ config: structuredClone(baseConfig) } as ConfigContext);
}
