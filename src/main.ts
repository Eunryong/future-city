import './ui/styles.css';
import type { components } from './types';
import { VillageScene } from './scene/VillageScene';
import { AppView } from './ui/AppView';

type BootstrapResponse = components['schemas']['BootstrapResponse'];
type SimulationResponse = components['schemas']['SimulationResponse'];

export async function fetchJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    throw new Error(`HTTP ${res.status} loading ${url}`);
  }
  return (await res.json()) as T;
}

export interface MountOptions {
  enable3d?: boolean;
  initialScenarioId?: string;
}

/**
 * Mounts the simulator UI.
 * CRITICAL RULE ([5] & [6]): Opening the page or switching scenarios ONLY loads saved replays
 * via GET /api/bootstrap — it NEVER calls POST /api/simulate (Gemini) until the user clicks "Run Village AI".
 */
export async function mountSimulatorApp(
  root: HTMLElement,
  opts: MountOptions = {},
): Promise<{ view: AppView; scene3d: VillageScene | null }> {
  const enable3d = opts.enable3d ?? true;
  const params = new URLSearchParams(window.location.search);
  const regionId = params.get('region') || 'goheung';
  const initialScenarioId =
    opts.initialScenarioId || params.get('scenario') || 'goheung_2035_ideal_night_a';

  let currentBootstrap = await fetchJson<BootstrapResponse>(
    `/api/bootstrap?regionId=${encodeURIComponent(regionId)}&scenarioId=${encodeURIComponent(initialScenarioId)}`,
  );

  let scene3d: VillageScene | null = null;
  let view: AppView | null = null;

  view = new AppView(root, currentBootstrap, currentBootstrap.savedReplay ?? null, {
    onSelectScenario: async (nextScenarioId: string) => {
      if (!view) return;
      view.setBusy(true);
      try {
        currentBootstrap = await fetchJson<BootstrapResponse>(
          `/api/bootstrap?regionId=${encodeURIComponent(regionId)}&scenarioId=${encodeURIComponent(nextScenarioId)}`,
        );
        const saved = currentBootstrap.savedReplay ?? null;
        scene3d?.setSimulationSteps(saved ? saved.steps : []);
        view.setBootstrapAndSimulation(currentBootstrap, saved);
      } finally {
        view.setBusy(false);
      }
    },
    onRunLiveGemini: async () => {
      if (!view) return;
      view.setBusy(true);
      try {
        const liveSim = await fetchJson<SimulationResponse>('/api/simulate', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            regionId: currentBootstrap.scenario.regionId,
            year: currentBootstrap.scenario.year,
            versionMode: currentBootstrap.scenario.versionMode,
            scenarioId: currentBootstrap.scenario.scenarioId,
          }),
        });
        scene3d?.setSimulationSteps(liveSim.steps);
        view.setSimulation(liveSim, true);
      } finally {
        view.setBusy(false);
      }
    },
    onReplaySaved: async () => {
      if (!view) return;
      view.setBusy(true);
      try {
        const replay = await fetchJson<SimulationResponse>(
          `/api/replay?scenarioId=${encodeURIComponent(currentBootstrap.scenario.scenarioId)}`,
        );
        scene3d?.setSimulationSteps(replay.steps);
        view.setSimulation(replay, true);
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

  if (enable3d) {
    scene3d = new VillageScene(view.getViewportElement(), currentBootstrap, view.getLocale());
    scene3d.setSimulationSteps(currentBootstrap.savedReplay?.steps ?? []);
    scene3d.setClockSeconds(0);
  }

  return { view, scene3d };
}

if (typeof window !== 'undefined' && document.querySelector('#app')) {
  const root = document.querySelector<HTMLElement>('#app')!;
  void mountSimulatorApp(root, { enable3d: true }).catch((err) => {
    console.error(err);
    root.innerHTML = `<div style="padding:24px;color:#f0786c;font-family:sans-serif;">
      Failed to connect to FastAPI simulation server. Ensure FastAPI is running on port 8787.<br/>
      <code>${String(err)}</code>
    </div>`;
  });
}
