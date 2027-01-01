import './ui/styles.css';
import type { components } from './types';
import { VillageScene, type CameraPreset } from './scene/VillageScene';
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
}

/**
 * Mounts the 2035 Goheung daily life experience.
 * CRITICAL RULE: Opening the page or replaying the default day NEVER calls Gemini!
 * Gemini is called ONLY when the user asks a custom question, selects an unsaved choice, or clicks re-run.
 */
export async function mountSimulatorApp(
  root: HTMLElement,
  opts: MountOptions = {},
): Promise<{ view: AppView; scene3d: VillageScene | null }> {
  const enable3d = opts.enable3d ?? true;
  const params = new URLSearchParams(window.location.search);
  const regionId = params.get('region') || 'goheung';

  const currentBootstrap = await fetchJson<BootstrapResponse>(
    `/api/bootstrap?regionId=${encodeURIComponent(regionId)}`,
  );

  const defaultMorning = currentBootstrap.savedMorningReplay ?? null;
  const defaultChoiceId =
    currentBootstrap.world.moments[0]?.choices.find((c) => c.isDefault)?.choiceId ||
    'morning_till_and_inspect';

  let currentChoiceId = defaultChoiceId;
  let scene3d: VillageScene | null = null;
  let view: AppView | null = null;

  view = new AppView(root, currentBootstrap, defaultMorning, {
    onSelectChoice: async (choiceId: string) => {
      if (!view) return;
      currentChoiceId = choiceId;
      // Default choice uses the saved verified Gemini run -> ZERO live Gemini calls!
      if (choiceId === defaultChoiceId && currentBootstrap.savedMorningReplay) {
        const saved = currentBootstrap.savedMorningReplay;
        scene3d?.setTimeOfDay('morning');
        scene3d?.setSimulationSteps(saved.steps);
        scene3d?.setClockSeconds(0);
        view.setSimulation(saved, true);
        return;
      }

      view.setBusy(true);
      try {
        const liveSim = await fetchJson<SimulationResponse>('/api/simulate-moment', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            regionId: currentBootstrap.world.regionId,
            year: currentBootstrap.world.year,
            versionMode: currentBootstrap.world.versionMode,
            momentId: 'morning',
            choiceId,
            carryOverElapsedSeconds: 0,
            carryOverCostKrw: 0,
          }),
        });
        scene3d?.setTimeOfDay('morning');
        scene3d?.setSimulationSteps(liveSim.steps);
        scene3d?.setClockSeconds(0);
        view.setSimulation(liveSim, true);
      } finally {
        view.setBusy(false);
      }
    },
    onAskQuestion: async (question: string) => {
      if (!view) return;
      view.setBusy(true);
      try {
        const liveSim = await fetchJson<SimulationResponse>('/api/simulate-moment', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            regionId: currentBootstrap.world.regionId,
            year: currentBootstrap.world.year,
            versionMode: currentBootstrap.world.versionMode,
            momentId: 'morning',
            choiceId: currentChoiceId,
            userQuestion: question,
            carryOverElapsedSeconds: 0,
            carryOverCostKrw: 0,
          }),
        });
        scene3d?.setTimeOfDay('morning');
        scene3d?.setSimulationSteps(liveSim.steps);
        scene3d?.setClockSeconds(0);
        view.setSimulation(liveSim, true);
      } finally {
        view.setBusy(false);
      }
    },
    onRunLiveGemini: async () => {
      if (!view) return;
      view.setBusy(true);
      try {
        const liveSim = await fetchJson<SimulationResponse>('/api/simulate-moment', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            regionId: currentBootstrap.world.regionId,
            year: currentBootstrap.world.year,
            versionMode: currentBootstrap.world.versionMode,
            momentId: 'morning',
            choiceId: currentChoiceId,
            carryOverElapsedSeconds: 0,
            carryOverCostKrw: 0,
          }),
        });
        scene3d?.setTimeOfDay('morning');
        scene3d?.setSimulationSteps(liveSim.steps);
        scene3d?.setClockSeconds(0);
        view.setSimulation(liveSim, true);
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
      scene3d?.setCameraPreset(preset, true);
    },
  });

  if (enable3d) {
    scene3d = new VillageScene(view.getViewportElement(), currentBootstrap, view.getLocale());
    scene3d.setTimeOfDay('morning');
    scene3d.setSimulationSteps(defaultMorning?.steps ?? []);
    scene3d.setClockSeconds(0);
    await scene3d.loadModelsAndPopulate();

    // Expose scene & view hooks on window for clean deterministic QA inspection
    (window as unknown as Record<string, unknown>).__villageDebug = {
      view,
      scene3d,
      setCamera: (p: CameraPreset) => view?.setCameraPresetUI(p),
    };
  }

  return { view, scene3d };
}

if (typeof window !== 'undefined' && document.querySelector('#app')) {
  const root = document.querySelector<HTMLElement>('#app')!;
  void mountSimulatorApp(root, { enable3d: true }).catch((err) => {
    console.error(err);
    root.innerHTML = `<div style="padding:24px;color:#8c3a2b;font-family:sans-serif;">
      Failed to connect to FastAPI simulation server on port 8787.<br/>
      <code>${String(err)}</code>
    </div>`;
  });
}
