/** Messages the service worker posts to an open page after a tap on a notification button. */
export interface SwDoseMessage { type: "dose-action"; action: "taken" | "snoozed"; medicationId: string; scheduledFor: string }
export interface DoseNotificationData { medicationId: string; scheduledFor: string }
export const isDoseMessage = (m: unknown): m is SwDoseMessage => typeof m === "object" && m !== null && (m as SwDoseMessage).type === "dose-action";
