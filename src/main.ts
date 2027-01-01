import './ui/styles.css';
import type { components } from './types';
import type { MomentId } from './i18n/messages';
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

const ORDERED_MOMENTS: MomentId[] = ['morning', 'afternoon', 'evening', 'night'];

const SAVED_NIGHT_KEY_BY_CHOICE: Record<string, string> = {
  goheung_2035_ideal_night_a: 'night_a',
  goheung_2035_ideal_night_b: 'night_b',
  goheung_2035_ideal_night_c: 'night_c',
};

/**
 * Mounts the 2035 Goheung full-day lived experience (Morning -> Afternoon -> Evening -> Night).
 * CRITICAL RULE: Opening the page, stepping through all 4 moments, or switching saved Night conditions A/B/C NEVER calls Gemini!
 * Gemini is called ONLY when the user asks a custom question, selects an unsaved choice, or clicks "Run Village AI Live".
 */
export async function mountSimulatorApp(
  root: HTMLElement,
  opts: MountOptions = {},
): Promise<{ view: AppView; scene3d: VillageScene | null }> {
  const enable3d = opts.enable3d ?? true;
  const params = new URLSearchParams(window.location.search);
  const regionId = params.get('region') || 'goheung';

  const bootstrap = await fetchJson<BootstrapResponse>(
    `/api/bootstrap?regionId=${encodeURIComponent(regionId)}`,
  );

  const savedReplays = bootstrap.savedMomentReplays ?? {};
  const defaultMorning = savedReplays['morning'] ?? bootstrap.savedMorningReplay ?? null;

  // Track active simulation per moment so cumulative time/cost carries forward across the day
  const momentRuns: Record<MomentId, SimulationResponse | null> = {
    morning: defaultMorning,
    afternoon: savedReplays['afternoon'] ?? null,
    evening: savedReplays['evening'] ?? null,
    night: savedReplays['night_a'] ?? bootstrap.savedReplay ?? null,
  };

  const selectedChoices: Record<MomentId, string> = {
    morning:
      bootstrap.world.moments.find((m) => m.momentId === 'morning')?.choices.find((c) => c.isDefault)
        ?.choiceId || 'morning_till_and_inspect',
    afternoon:
      bootstrap.world.moments
        .find((m) => m.momentId === 'afternoon')
        ?.choices.find((c) => c.isDefault)?.choiceId || 'afternoon_car_market_and_drone',
    evening:
      bootstrap.world.moments.find((m) => m.momentId === 'evening')?.choices.find((c) => c.isDefault)
        ?.choiceId || 'evening_robot_tidy_and_neighbor',
    night: 'goheung_2035_ideal_night_a',
  };

  let customizedRunOccurred = false;
  let scene3d: VillageScene | null = null;
  let view: AppView | null = null;

  function carryOverBefore(momentId: MomentId): { sec: number; cost: number } {
    const idx = ORDERED_MOMENTS.indexOf(momentId);
    if (idx <= 0) return { sec: 0, cost: 0 };
    let sec = 0;
    let cost = 0;
    for (let i = 0; i < idx; i++) {
      const m = momentRuns[ORDERED_MOMENTS[i]];
      if (m) {
        sec += m.totalElapsedSeconds;
        cost += m.totalCostKrw;
      }
    }
    return { sec: Math.round(sec * 10) / 10, cost };
  }

  function applyMomentToSceneAndView(momentId: MomentId, sim: SimulationResponse | null): void {
    momentRuns[momentId] = sim;
    scene3d?.setTimeOfDay(momentId);
    scene3d?.setSimulationSteps(sim?.steps ?? []);
    scene3d?.setClockSeconds(0);
    scene3d?.setCameraPreset('follow', true);
    view?.setMomentAndSimulation(momentId, sim, true);
    view?.setCameraPresetUI('follow');
  }

  async function loadSavedMomentWithContinuity(
    momentId: MomentId,
    choiceId: string,
  ): Promise<SimulationResponse | null> {
    const preKey = momentId === 'night' ? SAVED_NIGHT_KEY_BY_CHOICE[choiceId] || 'night_a' : momentId;
    const preloaded = savedReplays[preKey] ?? (momentId === 'morning' ? defaultMorning : null);
    const { sec, cost } = carryOverBefore(momentId);

    // If no earlier moment was customized and preloaded carry-over already matches, use preloaded directly (0 network calls!)
    if (
      preloaded &&
      !customizedRunOccurred &&
      Math.abs((preloaded.carryOverElapsedSeconds ?? 0) - sec) < 0.05 &&
      (preloaded.carryOverCostKrw ?? 0) === cost
    ) {
      return preloaded;
    }

    const scenarioId =
      momentId === 'night' ? choiceId : `goheung_2035_ideal_${momentId}`;
    return await fetchJson<SimulationResponse>(
      `/api/replay?scenarioId=${encodeURIComponent(scenarioId)}&carryOverElapsedSeconds=${sec}&carryOverCostKrw=${cost}`,
    );
  }

  view = new AppView(root, bootstrap, defaultMorning, {
    onSelectMoment: async (momentId: MomentId) => {
      if (!view) return;
      const cid = selectedChoices[momentId];
      const defaultCid =
        bootstrap.world.moments.find((m) => m.momentId === momentId)?.choices.find((c) => c.isDefault)
          ?.choiceId || cid;

      const isSavedChoice =
        momentId === 'night'
          ? Boolean(SAVED_NIGHT_KEY_BY_CHOICE[cid])
          : cid === defaultCid;

      if (isSavedChoice) {
        const sim = await loadSavedMomentWithContinuity(momentId, cid);
        applyMomentToSceneAndView(momentId, sim);
        return;
      }

      // Already ran a live choice for this moment earlier in the session
      if (momentRuns[momentId]) {
        applyMomentToSceneAndView(momentId, momentRuns[momentId]);
      }
    },

    onSelectChoice: async (momentId: MomentId, choiceId: string) => {
      if (!view) return;
      selectedChoices[momentId] = choiceId;

      const defaultCid =
        bootstrap.world.moments.find((m) => m.momentId === momentId)?.choices.find((c) => c.isDefault)
          ?.choiceId;
      const isSavedChoice =
        momentId === 'night'
          ? Boolean(SAVED_NIGHT_KEY_BY_CHOICE[choiceId])
          : choiceId === defaultCid;

      if (isSavedChoice) {
        const sim = await loadSavedMomentWithContinuity(momentId, choiceId);
        applyMomentToSceneAndView(momentId, sim);
        return;
      }

      // Unsaved alternative choice -> invoke live Village AI
      customizedRunOccurred = true;
      const { sec, cost } = carryOverBefore(momentId);
      view.setBusy(true);
      try {
        const liveSim = await fetchJson<SimulationResponse>('/api/simulate-moment', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            regionId: bootstrap.world.regionId,
            year: bootstrap.world.year,
            versionMode: bootstrap.world.versionMode,
            momentId,
            choiceId,
            carryOverElapsedSeconds: sec,
            carryOverCostKrw: cost,
          }),
        });
        applyMomentToSceneAndView(momentId, liveSim);
      } finally {
        view.setBusy(false);
      }
    },

    onAskQuestion: async (momentId: MomentId, question: string) => {
      if (!view) return;
      customizedRunOccurred = true;
      const { sec, cost } = carryOverBefore(momentId);
      view.setBusy(true);
      try {
        const liveSim = await fetchJson<SimulationResponse>('/api/simulate-moment', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            regionId: bootstrap.world.regionId,
            year: bootstrap.world.year,
            versionMode: bootstrap.world.versionMode,
            momentId,
            choiceId: selectedChoices[momentId],
            userQuestion: question,
            carryOverElapsedSeconds: sec,
            carryOverCostKrw: cost,
          }),
        });
        applyMomentToSceneAndView(momentId, liveSim);
      } finally {
        view.setBusy(false);
      }
    },

    onRunLiveGemini: async (momentId: MomentId) => {
      if (!view) return;
      customizedRunOccurred = true;
      const { sec, cost } = carryOverBefore(momentId);
      view.setBusy(true);
      try {
        const liveSim = await fetchJson<SimulationResponse>('/api/simulate-moment', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            regionId: bootstrap.world.regionId,
            year: bootstrap.world.year,
            versionMode: bootstrap.world.versionMode,
            momentId,
            choiceId: selectedChoices[momentId],
            carryOverElapsedSeconds: sec,
            carryOverCostKrw: cost,
          }),
        });
        applyMomentToSceneAndView(momentId, liveSim);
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
    scene3d = new VillageScene(view.getViewportElement(), bootstrap, view.getLocale());
    scene3d.setTimeOfDay('morning');
    scene3d.setSimulationSteps(defaultMorning?.steps ?? []);
    scene3d.setClockSeconds(0);
    await scene3d.loadModelsAndPopulate();

    (window as unknown as Record<string, unknown>).__villageDebug = {
      view,
      scene3d,
      setCamera: (p: CameraPreset) => view?.setCameraPresetUI(p),
      selectMoment: (m: MomentId) => view && void view['callbacks'].onSelectMoment(m),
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
