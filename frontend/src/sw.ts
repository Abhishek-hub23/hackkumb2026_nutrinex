/// <reference lib="webworker" />
import { clientsClaim } from "workbox-core";
import { cleanupOutdatedCaches, createHandlerBoundToURL, precacheAndRoute } from "workbox-precaching";
import { NavigationRoute, registerRoute } from "workbox-routing";
import type { DoseNotificationData, SwDoseMessage } from "./reminders/sw-messages";

declare const self: ServiceWorkerGlobalScope;

void self.skipWaiting();
clientsClaim();
cleanupOutdatedCaches();
precacheAndRoute(self.__WB_MANIFEST);
if (import.meta.env.PROD) registerRoute(new NavigationRoute(createHandlerBoundToURL("index.html"), { allowlist: [/^\/$/, /^\/(doctor|patient)(\/|$)/] }));

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const data = event.notification.data as DoseNotificationData | undefined;
  const action = event.action === "taken" ? "taken" : event.action === "snooze" ? "snoozed" : null;
  event.waitUntil((async () => {
    const [client] = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    if (client && action && data) {
      const msg: SwDoseMessage = { type: "dose-action", action, medicationId: data.medicationId, scheduledFor: data.scheduledFor };
      client.postMessage(msg);
    } else if (client) {
      await client.focus();
    } else {
      await self.clients.openWindow("/patient/reminders");
    }
  })());
});
