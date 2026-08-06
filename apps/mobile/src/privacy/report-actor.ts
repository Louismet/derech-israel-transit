import * as Crypto from 'expo-crypto';
import { Platform } from 'react-native';
import * as SecureStore from 'expo-secure-store';

const STORAGE_KEY = 'derech-report-actor-v1';
let pendingToken: Promise<string> | undefined;

export function getReportActorToken(): Promise<string> {
  pendingToken ??= loadOrCreateToken();
  return pendingToken;
}

async function loadOrCreateToken(): Promise<string> {
  const existing = await readToken();
  if (existing) return existing;
  const token = `${Crypto.randomUUID()}${Crypto.randomUUID()}`;
  await writeToken(token);
  return token;
}

async function readToken(): Promise<string | null> {
  if (Platform.OS === 'web') {
    return typeof localStorage === 'undefined' ? null : localStorage.getItem(STORAGE_KEY);
  }
  return SecureStore.getItemAsync(STORAGE_KEY);
}

async function writeToken(token: string): Promise<void> {
  if (Platform.OS === 'web') {
    if (typeof localStorage !== 'undefined') localStorage.setItem(STORAGE_KEY, token);
    return;
  }
  await SecureStore.setItemAsync(STORAGE_KEY, token, {
    keychainAccessible: SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY,
  });
}
