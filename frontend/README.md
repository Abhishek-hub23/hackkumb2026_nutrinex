# NutriNex frontend

Patient and Doctor views over the NutriNex engine. React 18, TypeScript, Vite, Tailwind.

## Run it

Needs Node 20 or newer, and the backend's Python environment.

```bash
cd frontend && npm install     # once
cd .. && make dev              # API on :8000 and the app on http://localhost:5173
```

Or start them separately:

```bash
uvicorn app.main:app --reload --port 8000
cd frontend && npm run dev
```

| Command | Does |
|---|---|
| `npm run dev` | Development server. `/api` is proxied to port 8000; set `NUTRINEX_BACKEND` to use another address. |
| `npm run build` | Type-check and build to `dist/`. Set `VITE_API_BASE` to the backend's public URL first. |
| `npm run preview` | Serve the built app on port 4173, with the same proxy. |
| `npm test` | Unit and rendering tests. |

After `npm install` nothing is fetched from the internet. Fonts, icons and animations are in the bundle.

## Font

San Francisco, through the system names `-apple-system` and `BlinkMacSystemFont`. Apple devices show it.
Apple's licence does not allow shipping the font file, so Windows and Android show their own system font.

## Where data lives

Analysis comes from the engine on every run. Patient profile, medicines, dose log, food decisions and the shared
result are kept in this browser's `localStorage` behind `src/care/repository.ts`. To move them to the backend,
add endpoints B2, B3, B4 and B6, then change one line in `src/care/index.ts`.

| Item | Status |
|---|---|
| B1 full gate results | Done: `GET /gates/{name}` |
| B2 patients and stored analyses | Needed |
| B3 medication schedule | Needed |
| B4 dose log and adherence | Needed |
| B5 background push | Needed. Client code is in `src/reminders/push.ts`, off unless `VITE_ENABLE_WEB_PUSH=true`. |
| B6 diet suggestions and approval | Needed |
| B7 roles and login | Needed |

## Before real use

The food catalogue, its cautions and the grapefruit drug list are a starting point and have not been reviewed by a
clinician or dietitian. A doctor must approve each food before a patient sees it.

## One address, no Node

The engine serves the built app itself: `uvicorn app.main:app --port 8000`, then open
http://localhost:8000. The earlier board is at `/classic`. After changing anything in `src/`,
run `npm run build` and commit `dist/`, or port 8000 keeps showing the previous build.
