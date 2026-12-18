import { useDiet, useMedications, usePatient } from "../care/hooks";
import { visibleFoods } from "../diet/engine";

export function useApprovedFoods() {
  const diet = useDiet(), patient = usePatient(), meds = useMedications();
  return { foods: visibleFoods(diet, patient, meds.filter((m) => m.status !== "stopped").map((m) => m.name)), waiting: diet.some((d) => d.status === "pending") };
}
