import type { CareRepository } from "./repository";
import { LocalCareRepository } from "./local";

// To move care data to the backend, swap this line for: new HttpCareRepository(patientId)
export const care: CareRepository = new LocalCareRepository();
