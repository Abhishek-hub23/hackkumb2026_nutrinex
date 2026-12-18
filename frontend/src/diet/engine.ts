import type { DietSuggestion, PatientProfile } from "../care/types";
import { CATALOG, foodById, type Food, type FoodTag } from "./catalog";

/** Cancer medicines processed by CYP3A, where grapefruit can change the blood level. Names only, matched as whole words. */
const CYP3A_DRUGS = [
  "olaparib", "talazoparib", "sotorasib", "vemurafenib", "dabrafenib", "trametinib", "osimertinib", "erlotinib", "gefitinib", "imatinib",
  "palbociclib", "ribociclib", "abemaciclib", "everolimus", "lapatinib", "crizotinib", "ibrutinib", "docetaxel", "paclitaxel", "tamoxifen",
  "niraparib", "rucaparib", "ondansetron", "aprepitant",
];
export const GRAPEFRUIT_CAUTION = "Grapefruit and Seville orange can interact with some cancer medicines. Check with your doctor.";
export const ANTIOXIDANT_CAUTION = "Food sources are generally fine; high-dose antioxidant supplements during chemotherapy/radiotherapy should be reviewed.";
const FLAG_CAUTIONS: Record<string, string> = {
  cyp3a_grapefruit: GRAPEFRUIT_CAUTION,
  green_tea: "Green tea can interact with some medicines. Please confirm it suits this patient's list.",
  spice_amounts_only: "Cooking amounts only. Concentrated turmeric or curcumin supplements need a separate review.",
  potassium: "High in potassium. Check kidney function and current medicines.",
  pasteurised_only: "Use pasteurised milk products only if blood counts are low.",
  cook_through: "Must be cooked through, especially if blood counts are low.",
};

export const takesCyp3aDrug = (drugs: string[]) =>
  drugs.some((d) => d.toLowerCase().split(/[^a-z]+/).some((word) => CYP3A_DRUGS.includes(word)));

/** Everyday words people type for the catalogue's allergen groups. */
const ALLERGEN_WORDS: Record<string, string[]> = {
  milk: ["milk", "dairy", "lactose", "curd", "dahi", "paneer", "cheese"],
  nuts: ["nuts", "nut", "tree nut", "tree nuts", "walnut", "walnuts", "almond", "almonds", "cashew", "cashews"],
  peanut: ["peanut", "peanuts", "groundnut", "groundnuts", "nuts", "nut"],
  gluten: ["gluten", "wheat", "coeliac", "celiac", "oats"],
  egg: ["egg", "eggs"], fish: ["fish", "seafood", "shellfish"], soy: ["soy", "soya", "tofu"], sesame: ["sesame", "til"],
};

/** The hard limits: diet, allergies, dislikes. Also re-checked before showing a food that was approved earlier. */
export function fitsProfile(food: Food, p: PatientProfile): boolean {
  const name = `${food.id} ${food.name}`.toLowerCase();
  const names = (w: string) => { const t = w.trim().toLowerCase(); return t.length > 1 && name.includes(t); };
  return food.dietOk.includes(p.dietPreference)
    && !food.allergens.some((a) => p.allergies.some((x) => (ALLERGEN_WORDS[a] ?? [a]).includes(x.trim().toLowerCase())))
    && !p.allergies.some(names) && !p.dislikes.some(names);
}

export function cautionsFor(food: Food, p: PatientProfile): string[] {
  const out = (food.interactionFlags ?? []).map((f) => FLAG_CAUTIONS[f]).filter(Boolean);
  if (p.treatmentPhase === "during_treatment" && food.tags.includes("antioxidant_rich")) out.push(ANTIOXIDANT_CAUTION);
  return out;
}

export function scoreFood(food: Food, p: PatientProfile): number {
  const helps = food.goodFor.filter((s) => p.currentSymptoms.includes(s)).length;
  const hurts = food.avoidIf.filter((s) => p.currentSymptoms.includes(s)).length;
  const easy = p.currentSymptoms.length > 0 && (food.tags.includes("gentle") || food.tags.includes("hydrating")) ? 1 : 0;
  const protein = p.treatmentPhase === "during_treatment" && food.tags.includes("protein") ? 2 : 0;
  return helps * 3 - hurts * 6 + easy + protein + (food.cuisines.includes(p.cuisine) ? 2 : 0);
}

const SYMPTOM_TEXT: Record<string, string> = { nausea: "nausea", low_appetite: "low appetite", mouth_sores: "mouth sores", diarrhoea: "diarrhoea", constipation: "constipation", taste_changes: "taste changes", fatigue: "tiredness" };

function reasons(food: Food, p: PatientProfile): string[] {
  const out = [`Fits a ${p.dietPreference.replace("_", "-")} diet`];
  if (food.cuisines.includes(p.cuisine) && p.cuisine !== "other") out.push(`Familiar in ${p.cuisine.split("_").map((w) => w.charAt(0).toUpperCase() + w.slice(1)).join(" ")} cooking`);
  food.goodFor.filter((s) => p.currentSymptoms.includes(s)).forEach((s) => out.push(`Often manageable with ${SYMPTOM_TEXT[s]}`));
  if (p.treatmentPhase === "during_treatment" && food.tags.includes("protein")) out.push("Protein during treatment");
  return out;
}

export const SECTIONS: FoodTag[] = ["anti_inflammatory", "antioxidant_rich", "gentle", "protein"];

/**
 * Builds food ideas from the patient's diet, culture, allergies, symptoms and treatment phase.
 * Drug names are used only to leave grapefruit out or add a caution. Genomic findings are never a reason to suggest a food.
 */
export function generateSuggestions(p: PatientProfile, drugs: string[], perSection = 4, foods: Food[] = CATALOG): DietSuggestion[] {
  const noGrapefruit = takesCyp3aDrug(drugs) || p.treatmentPhase === "during_treatment";
  const ranked = foods
    .filter((f) => fitsProfile(f, p))
    .filter((f) => !(noGrapefruit && f.interactionFlags?.includes("cyp3a_grapefruit")))
    .map((f) => ({ f, s: scoreFood(f, p) }))
    .filter((x) => x.s >= 0)
    .sort((a, b) => b.s - a.s || a.f.id.localeCompare(b.f.id));
  const chosen = new Map<string, Food>();
  for (const tag of SECTIONS) ranked.filter((x) => x.f.tags.includes(tag) && !chosen.has(x.f.id)).slice(0, perSection).forEach((x) => chosen.set(x.f.id, x.f));
  return [...chosen.values()].map((f) => ({ id: `diet-${f.id}`, foodId: f.id, reasonTags: reasons(f, p), cautions: cautionsFor(f, p), status: "pending" as const }));
}

/** Keeps every decision the doctor has made and replaces only what is still pending. */
export function mergeSuggestions(existing: DietSuggestion[], generated: DietSuggestion[]): DietSuggestion[] {
  const decided = existing.filter((s) => s.status !== "pending");
  return [...decided, ...generated.filter((g) => !decided.some((d) => d.foodId === g.foodId))];
}

/** What the patient may see: approved by the doctor, and still compatible with today's profile and medicines. */
export function visibleFoods(all: DietSuggestion[], p: PatientProfile, drugs: string[] = []): { food: Food; suggestion: DietSuggestion }[] {
  const cyp = takesCyp3aDrug(drugs);
  return all.flatMap((suggestion) => {
    const food = foodById.get(suggestion.foodId);
    const ok = food && suggestion.status === "approved" && fitsProfile(food, p) && !(cyp && food.interactionFlags?.includes("cyp3a_grapefruit"));
    return ok ? [{ food, suggestion }] : [];
  });
}
