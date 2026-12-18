import { describe, expect, it } from "vitest";
import { DEFAULT_PROFILE, type PatientProfile } from "../care/types";
import { CATALOG, foodById } from "./catalog";
import { ANTIOXIDANT_CAUTION, generateSuggestions, GRAPEFRUIT_CAUTION, mergeSuggestions, scoreFood, takesCyp3aDrug, visibleFoods, cautionsFor } from "./engine";

const p = (x: Partial<PatientProfile> = {}): PatientProfile => ({ ...DEFAULT_PROFILE, ...x });
const foods = (x: Partial<PatientProfile>, drugs: string[] = []) => generateSuggestions(p(x), drugs, 99).map((s) => foodById.get(s.foodId)!);

describe("diet engine", () => {
  it("respects the diet", () => {
    expect(foods({ dietPreference: "vegan" }).every((f) => f.dietOk.includes("vegan") && !f.allergens.includes("milk"))).toBe(true);
    const jain = foods({ dietPreference: "jain" }).map((f) => f.id);
    ["ginger", "carrot", "beetroot", "egg", "fish"].forEach((id) => expect(jain).not.toContain(id));
  });
  it("removes allergens, whatever everyday word is used", () => {
    for (const word of ["milk", "Dairy", "lactose"]) expect(foods({ allergies: [word] }).some((f) => f.allergens.includes("milk"))).toBe(false);
    const nutFree = foods({ allergies: ["nuts"] });
    expect(nutFree.some((f) => f.allergens.includes("nuts") || f.allergens.includes("peanut"))).toBe(false);
    expect(foods({ allergies: ["Banana"] }).map((f) => f.id)).not.toContain("banana");
  });
  it("removes disliked foods", () => expect(foods({ dislikes: ["pumpkin"] }).map((f) => f.id)).not.toContain("pumpkin"));
  it("ranks gentle food up when the patient feels sick", () => {
    const sick = p({ currentSymptoms: ["nausea", "diarrhoea"] });
    expect(scoreFood(foodById.get("khichdi")!, sick)).toBeGreaterThan(scoreFood(foodById.get("rajma")!, sick));
    expect(foods({ currentSymptoms: ["mouth_sores"] }).map((f) => f.id)).not.toContain("orange");
  });
  it("leaves grapefruit out for CYP3A medicines, and cautions otherwise", () => {
    expect(takesCyp3aDrug(["Olaparib 300 mg"])).toBe(true);
    expect(takesCyp3aDrug(["Vitamin D3"])).toBe(false);
    const base = { cuisine: "other" as const, treatmentPhase: "after_treatment" as const };
    expect(foods(base, ["Olaparib"]).map((f) => f.id)).not.toContain("grapefruit");
    expect(foods(base).map((f) => f.id)).toContain("grapefruit");
    expect(cautionsFor(foodById.get("grapefruit")!, p(base))).toContain(GRAPEFRUIT_CAUTION);
  });
  it("adds the antioxidant caution during treatment only", () => {
    const amla = foodById.get("amla")!;
    expect(cautionsFor(amla, p())).toContain(ANTIOXIDANT_CAUTION);
    expect(cautionsFor(amla, p({ treatmentPhase: "after_treatment" }))).not.toContain(ANTIOXIDANT_CAUTION);
  });
  it("starts everything as pending and keeps the doctor's decisions", () => {
    const made = generateSuggestions(p(), []);
    expect(made.every((s) => s.status === "pending")).toBe(true);
    const kept = mergeSuggestions([{ ...made[0], status: "rejected" }], made);
    expect(kept.filter((s) => s.foodId === made[0].foodId)).toEqual([{ ...made[0], status: "rejected" }]);
  });
  it("shows the patient approved foods only, and hides one that now conflicts", () => {
    const all = [{ id: "1", foodId: "almond", reasonTags: [], cautions: [], status: "approved" as const }, { id: "2", foodId: "banana", reasonTags: [], cautions: [], status: "pending" as const }];
    expect(visibleFoods(all, p()).map((x) => x.food.id)).toEqual(["almond"]);
    expect(visibleFoods(all, p({ allergies: ["nuts"] }))).toEqual([]);
  });
  it("makes no medical claims", () => {
    const text = CATALOG.map((f) => `${f.why} ${f.servingIdea}`).join(" ");
    expect(text).not.toMatch(/cancer|tumou?r|cure|dna|immun|fight/i);
    expect(new Set(CATALOG.map((f) => f.id)).size).toBe(CATALOG.length);
  });
});
