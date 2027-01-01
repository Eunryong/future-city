# Future Rural Korea Simulator — Goheung 2035 (Ideal Version)

3D rural assistive-technology simulator demonstrating the **"Sudden Night Health Alert in Goheung (2035 · Ideal Version)"** scene without hardcoding region, year, or version mode in application logic.

## Stack & Architecture

- **Frontend:** TypeScript, Vite, `three.js` (`src/`)
- **Backend:** Python **FastAPI** + **`google-genai >= 3.8.0`** Interactions API (`server/`)
- **Shared Data:** Region maps, Copernicus 90m terrain, product catalog, scenarios, and verified fallback replays (`data/`)
- **Generated Types:** `src/types.ts` is auto-generated from FastAPI's OpenAPI document (`npm run gen:types`).

## Quick Start

### 1. Start the FastAPI Server (Terminal 1)

```bash
cd server
uv sync
# Optional: set GEMINI_API_KEY in server shell only (never in browser or git)
# export GEMINI_API_KEY="your-gemini-api-key"
# export GEMINI_MODEL="gemini-helium"
uv run uvicorn app.main:app --host 127.0.0.1 --port 8787
```

### 2. Start the Vite Frontend (Terminal 2)

```bash
npm install
npm run dev
```

Open `http://127.0.0.1:5173`.

## Regenerating Map Data & OpenAPI Types

```bash
# Rebuild Goheung-eup local-meter OSM map + Copernicus 90m terrain
cd server && uv run python ../scripts/build_goheung_map.py

# Regenerate src/types.ts from FastAPI OpenAPI schema
npm run gen:types
```

## Automated Verification Suites

```bash
# Server QA checks (capabilities, road adherence, driveways, 2D/3D collisions, common clock, Gemini guardrails)
cd server && uv run pytest -v

# UI number parity check (verifies displayed times & costs match server response)
npm test

# Type-check & production bundle
npm run build
```
