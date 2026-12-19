import { API_BASE } from "../api/client";

/** Background Web Push needs backend item B5. Off unless VITE_ENABLE_WEB_PUSH=true. */
export const WEB_PUSH_ENABLED = import.meta.env.VITE_ENABLE_WEB_PUSH === "true";

export async function subscribeToPush(patientId: string): Promise<boolean> {
  if (!WEB_PUSH_ENABLED || !("serviceWorker" in navigator) || !("PushManager" in window)) return false;
  const res = await fetch(`${API_BASE}/push/vapid-public-key`);
  if (!res.ok) return false;
  const { key } = (await res.json()) as { key: string };
  const raw = atob(key.replace(/-/g, "+").replace(/_/g, "/"));
  const reg = await navigator.serviceWorker.ready;
  const sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: Uint8Array.from(raw, (c) => c.charCodeAt(0)) });
  const saved = await fetch(`${API_BASE}/patients/${patientId}/push/subscribe`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(sub) });
  return saved.ok;
}
