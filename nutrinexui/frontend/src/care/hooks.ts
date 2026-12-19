import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { care } from ".";
import { DEFAULT_PROFILE } from "./types";

const q = <T,>(key: string, fn: () => Promise<T>) => ({ queryKey: ["care", key], queryFn: fn, staleTime: Infinity, networkMode: "always" as const });

export const usePatientQuery = () => useQuery(q("patient", () => care.getPatient()));
export const usePatient = () => usePatientQuery().data ?? DEFAULT_PROFILE;
export const useSharedAnalysis = () => useQuery(q("analysis", () => care.getLatestAnalysis())).data ?? null;
export const useMedications = () => useQuery(q("medications", () => care.listMedications())).data ?? [];
export const useDoses = () => useQuery(q("doses", () => care.listDoseEvents("0000", "9999"))).data ?? [];
export const useDiet = () => useQuery(q("diet", () => care.listDietSuggestions())).data ?? [];

/** Mount once. Refreshes every care query when the repository changes, in any tab. */
export function useCareSync() {
  const qc = useQueryClient();
  useEffect(() => care.subscribe(() => void qc.invalidateQueries({ queryKey: ["care"] })), [qc]);
}
