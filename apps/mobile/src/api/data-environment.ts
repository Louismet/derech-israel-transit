import { useSyncExternalStore } from 'react';

export const DATA_ENVIRONMENT_HEADER = 'X-Derech-Data-Environment';

export type RuntimeDataEnvironment =
  | 'local_demo'
  | 'server_unknown'
  | 'server_demo'
  | 'official';

type EnvironmentListener = () => void;

export class DataEnvironmentTracker {
  private value: RuntimeDataEnvironment;
  private readonly listeners = new Set<EnvironmentListener>();

  constructor(readonly hasConfiguredServer: boolean) {
    this.value = hasConfiguredServer ? 'server_unknown' : 'local_demo';
  }

  readonly getSnapshot = () => this.value;

  readonly subscribe = (listener: EnvironmentListener) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  observeResponseHeader(value: string | null) {
    if (!this.hasConfiguredServer) return;
    const next: RuntimeDataEnvironment = value === 'official'
      ? 'official'
      : value === 'demo'
        ? 'server_demo'
        : 'server_unknown';
    if (next === this.value) return;
    this.value = next;
    for (const listener of this.listeners) listener();
  }

  get usesLocalFixtures() {
    return this.value === 'local_demo';
  }

  get fixtureMode() {
    return this.value !== 'official';
  }
}

export const configuredApiUrl = process.env.EXPO_PUBLIC_API_URL?.replace(/\/$/, '');
export const runtimeDataEnvironment = new DataEnvironmentTracker(Boolean(configuredApiUrl));

export function useRuntimeDataEnvironment() {
  return useSyncExternalStore(
    runtimeDataEnvironment.subscribe,
    runtimeDataEnvironment.getSnapshot,
    runtimeDataEnvironment.getSnapshot,
  );
}
