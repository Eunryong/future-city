import './ui/styles.css';
import type { components } from './types';
import { VillageScene } from './scene/VillageScene';
import { AppView } from './ui/AppView';

type BootstrapResponse = components['schemas']['BootstrapResponse'];
type SimulationResponse = components['schemas']['SimulationResponse'];

async function fetchJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    throw new Error(`HTTP ${res.status} loading ${url}`);
  }
  return (await res.json()) as T;
}

async function bootstrapApp(): Promise<void> {
  const root = document.querySelector<HTMLElement>('#app');
  if (!root) throw new Error('#app container missing');

  const params = new URLSearchParams(window.location.search);
  const regionId = params.get('region') || 'goheung';
  const scenarioId = params.get('scenario') || 'goheung_2035_ideal_night_illness';

  const bootstrap = await fetchJson<BootstrapResponse>(
    `/api/bootstrap?regionId=${encodeURIComponent(regionId)}&scenarioId=${encodeURIComponent(scenarioId)}`,
  );

  // Initial load executes /api/simulate (uses live Gemini when GEMINI_API_KEY is set on server, or saved replay otherwise)
  const initialSim = await fetchJson<SimulationResponse>('/api/simulate', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      regionId: bootstrap.scenario.regionId,
      year: bootstrap.scenario.year,
      versionMode: bootstrap.scenario.versionMode,
      scenarioId: bootstrap.scenario.scenarioId,
      forceReplay: false,
    }),
  });

  let scene3d: VillageScene | null = null;
  let view: AppView | null = null;

  view = new AppView(root, bootstrap, initialSim, {
    onRunSimulation: async (forceReplay: boolean) => {
      if (!view) return;
      view.setBusy(true);
      try {
        const nextSim = await fetchJson<SimulationResponse>('/api/simulate', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            regionId: bootstrap.scenario.regionId,
            year: bootstrap.scenario.year,
            versionMode: bootstrap.scenario.versionMode,
            scenarioId: bootstrap.scenario.scenarioId,
            forceReplay,
          }),
        });
        scene3d?.setSimulationSteps(nextSim.steps);
        view.setSimulation(nextSim, true);
      } finally {
        view.setBusy(false);
      }
    },
    onLocaleChange: (locale) => {
      scene3d?.setLocale(locale);
    },
    onClockChange: (clockSec) => {
      scene3d?.setClockSeconds(clockSec);
    },
    onCameraPresetChange: (preset) => {
      scene3d?.setCameraPreset(preset);
    },
  });

  scene3d = new VillageScene(view.getViewportElement(), bootstrap, view.getLocale());
  scene3d.setSimulationSteps(initialSim.steps);
  scene3d.setClockSeconds(0);
}

void bootstrapApp().catch((err) => {
  console.error(err);
  const root = document.querySelector<HTMLElement>('#app');
  if (root) {
    root.innerHTML = `<div style="padding:24px;color:#f0786c;font-family:sans-serif;">
      Failed to connect to FastAPI simulation server. Ensure FastAPI is running on port 8787.<br/>
      <code>${String(err)}</code>
    </div>`;
  }
});
