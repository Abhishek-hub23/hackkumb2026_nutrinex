import { useEffect, useRef, useState } from "react";
import { logDose } from "../care/actions";
import { useDoses, useMedications } from "../care/hooks";
import { addDays, doseKey, track, type TrackedDose } from "./scheduler";
import { isDoseMessage, type DoseNotificationData } from "./sw-messages";

export function useNow(everyMs = 20_000) {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const tick = () => setNow(new Date());
    const t = setInterval(tick, everyMs);
    document.addEventListener("visibilitychange", tick);
    return () => { clearInterval(t); document.removeEventListener("visibilitychange", tick); };
  }, [everyMs]);
  return now;
}

const SEEN = "nutrinex-notified";
const readSeen = (): string[] => { try { return JSON.parse(localStorage.getItem(SEEN) ?? "[]") as string[]; } catch { return []; } };

async function notify(d: TrackedDose) {
  if (!("Notification" in window) || Notification.permission !== "granted" || !("serviceWorker" in navigator)) return;
  const reg = await navigator.serviceWorker.getRegistration();
  const data: DoseNotificationData = { medicationId: d.med.id, scheduledFor: d.scheduledFor };
  // `actions` is missing from TypeScript's NotificationOptions but supported by browsers.
  const options = {
    body: [d.med.dose, d.med.instructions].filter(Boolean).join(", "), tag: doseKey(d), data, icon: "/icon.svg", requireInteraction: true,
    actions: [{ action: "taken", title: "Taken" }, { action: "snooze", title: "Snooze 15 min" }],
  };
  await reg?.showNotification(`Time for ${d.med.name}`, options);
}

/** Runs once at the app root: fires a notification per due dose and returns the doses due right now. */
export function useReminderEngine(): TrackedDose[] {
  const meds = useMedications(); const events = useDoses(); const now = useNow();
  const due = track(meds, events, addDays(now, -1), now, now).filter((d) => d.state === "due");
  const signature = due.map((d) => `${doseKey(d)}|${+d.remindAt}`).join();
  const latest = useRef(due); latest.current = due;

  useEffect(() => {
    const seen = readSeen();
    const fresh = latest.current.filter((d) => !seen.includes(`${doseKey(d)}|${+d.remindAt}`));
    if (!fresh.length) return;
    localStorage.setItem(SEEN, JSON.stringify([...seen, ...fresh.map((d) => `${doseKey(d)}|${+d.remindAt}`)].slice(-200)));
    fresh.forEach((d) => void notify(d));
  }, [signature]);

  useEffect(() => {
    if (!("serviceWorker" in navigator)) return;
    const on = (e: MessageEvent) => { if (isDoseMessage(e.data)) void logDose(e.data.medicationId, e.data.scheduledFor, e.data.action); };
    navigator.serviceWorker.addEventListener("message", on);
    return () => navigator.serviceWorker.removeEventListener("message", on);
  }, []);
  return due;
}
