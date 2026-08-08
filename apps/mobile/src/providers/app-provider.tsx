import NetInfo from '@react-native-community/netinfo';
import { focusManager, QueryClient, onlineManager } from '@tanstack/react-query';
import { PersistQueryClientProvider } from '@tanstack/react-query-persist-client';
import type { NotificationResponse } from 'expo-notifications';
import { router } from 'expo-router';
import { type PropsWithChildren, useEffect, useRef, useState } from 'react';
import { AppState, Platform } from 'react-native';

import { api } from '@/api/client';
import { useRuntimeDataEnvironment } from '@/api/data-environment';
import {
  clearTransitCache,
  shouldPersistTransitMutation,
  shouldPersistTransitQuery,
  TRANSIT_CACHE_BUSTER,
  TRANSIT_CACHE_MAX_AGE_MS,
  transitPersister,
} from '@/offline/transit-cache';
import { PassengerLocationProvider } from '@/location/passenger-location';
import { notificationDestination } from '@/notifications/notification-deep-links';

onlineManager.setEventListener((setOnline) =>
  NetInfo.addEventListener((state) => setOnline(state.isConnected ?? true)),
);

if (Platform.OS !== 'web') {
  void import('expo-notifications').then((Notifications) => {
    Notifications.setNotificationHandler({
      handleNotification: async () => ({
        shouldShowBanner: true,
        shouldShowList: true,
        shouldPlaySound: true,
        shouldSetBadge: false,
      }),
    });
  });
}

export function AppProvider({ children }: PropsWithChildren) {
  const dataEnvironment = useRuntimeDataEnvironment();
  const previousDataEnvironment = useRef(dataEnvironment);
  const [queryClient] = useState(() => new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 30_000,
        gcTime: 24 * 60 * 60_000,
        retry: 2,
        networkMode: 'offlineFirst',
      },
      mutations: { retry: 0, networkMode: 'online' },
    },
  }));

  useEffect(() => {
    if (previousDataEnvironment.current === dataEnvironment) return;
    previousDataEnvironment.current = dataEnvironment;
    void clearTransitCache(queryClient);
  }, [dataEnvironment, queryClient]);

  useEffect(() => {
    if (!api.hasConfiguredServer) return;
    const controller = new AbortController();
    void api.verifyDataEnvironment(controller.signal).catch(() => {
      // The environment remains explicitly unverified until a valid receipt arrives.
    });
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (Platform.OS === 'web') return;
    focusManager.setFocused(AppState.currentState === 'active');
    const subscription = AppState.addEventListener('change', (status) => {
      focusManager.setFocused(status === 'active');
    });
    return () => {
      subscription.remove();
      focusManager.setFocused(undefined);
    };
  }, []);

  useEffect(() => {
    if (Platform.OS === 'web') return;
    let active = true;
    let removeListener: (() => void) | undefined;
    void import('expo-notifications').then((Notifications) => {
      const openResponse = (response: NotificationResponse | null) => {
        const destination = notificationDestination(
          response?.notification.request.content.data,
        );
        if (!destination) return false;
        router.push(destination);
        return true;
      };
      const initialResponse = Notifications.getLastNotificationResponse();
      if (initialResponse) {
        openResponse(initialResponse);
        Notifications.clearLastNotificationResponse();
      }
      if (!active) return;
      const subscription = Notifications.addNotificationResponseReceivedListener((response) => {
        openResponse(response);
        Notifications.clearLastNotificationResponse();
      });
      removeListener = () => subscription.remove();
    });
    return () => {
      active = false;
      removeListener?.();
    };
  }, []);

  return (
    <PersistQueryClientProvider
      client={queryClient}
      persistOptions={{
        persister: transitPersister,
        buster: TRANSIT_CACHE_BUSTER,
        maxAge: TRANSIT_CACHE_MAX_AGE_MS,
        dehydrateOptions: {
          shouldDehydrateMutation: shouldPersistTransitMutation,
          shouldDehydrateQuery: shouldPersistTransitQuery,
        },
      }}
    >
      <PassengerLocationProvider>{children}</PassengerLocationProvider>
    </PersistQueryClientProvider>
  );
}
