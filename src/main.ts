import { VillageScene, type CameraPreset } from './scene/VillageScene';
import type { components } from './types';
import { pickText, type Locale } from './i18n/messages';

type BootstrapResponse = components['schemas']['BootstrapResponse'];
type SimulationResponse = components['schemas']['SimulationResponse'];

async function init() {
  const appEl = document.getElementById('app');
  if (!appEl) return;

  let locale: Locale = 'en';
  let scene: VillageScene | null = null;

  const sceneContainer = document.createElement('div');
  sceneContainer.className = 'scene-container';
  appEl.appendChild(sceneContainer);

  const uiContainer = document.createElement('div');
  uiContainer.className = 'ui-container';
  appEl.appendChild(uiContainer);

  try {
    const res = await fetch('/api/bootstrap');
    if (!res.ok) throw new Error(`Bootstrap failed: ${res.statusText}`);
    const bootstrap: BootstrapResponse = await res.json();

    scene = new VillageScene(sceneContainer, bootstrap, locale);

    const controls = document.createElement('div');
    controls.className = 'ui-controls';

    const langBtn = document.createElement('button');
    langBtn.textContent = locale === 'en' ? '한국어' : 'English';
    langBtn.onclick = () => {
      locale = locale === 'en' ? 'ko' : 'en';
      langBtn.textContent = locale === 'en' ? '한국어' : 'English';
      scene?.setLocale(locale);
    };
    controls.appendChild(langBtn);

    const presets: CameraPreset[] = ['overview', 'resident', 'hospital'];
    for (const preset of presets) {
      const btn = document.createElement('button');
      btn.textContent = preset;
      btn.onclick = () => scene?.setCameraPreset(preset);
      controls.appendChild(btn);
    }

    const simBtn = document.createElement('button');
    simBtn.textContent = locale === 'en' ? 'Run Simulation' : '시뮬레이션 실행';
    simBtn.onclick = async () => {
      simBtn.disabled = true;
      try {
        const simRes = await fetch('/api/simulate', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            regionId: bootstrap.scenario.regionId,
            scenarioId: bootstrap.scenario.scenarioId,
            year: bootstrap.scenario.year,
            versionMode: bootstrap.scenario.versionMode,
          }),
        });
        if (simRes.ok) {
          const simData: SimulationResponse = await simRes.json();
          scene?.setSimulationSteps(simData.steps);
        }
      } catch (err) {
        console.error('Simulation error', err);
      } finally {
        simBtn.disabled = false;
      }
    };
    controls.appendChild(simBtn);

    uiContainer.appendChild(controls);
  } catch (err) {
    console.error('Init error', err);
    uiContainer.textContent = pickText(
      { en: 'Failed to connect to simulator server.', ko: '시뮬레이터 서버 연결 실패.' },
      locale,
    );
  }
}

init();
