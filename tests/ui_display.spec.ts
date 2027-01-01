import { readFileSync } from 'node:fs';
import path from 'node:path';
import { describe, expect, it } from 'vitest';
import type { components } from '../src/types';
import { formatKrw, formatSeconds, type Locale } from '../src/i18n/messages';
import { AppView } from '../src/ui/AppView';

type BootstrapResponse = components['schemas']['BootstrapResponse'];
type SimulationResponse = components['schemas']['SimulationResponse'];

const ROOT = path.resolve(__dirname, '..');

function loadBootstrapFixture(): BootstrapResponse {
  const region = JSON.parse(readFileSync(path.join(ROOT, 'data/regions/goheung/region.json'), 'utf-8'));
  const scenario = JSON.parse(
    readFileSync(path.join(ROOT, 'data/scenarios/goheung_2035_ideal_night_illness.json'), 'utf-8'),
  );
  const catalog = JSON.parse(readFileSync(path.join(ROOT, 'data/products/catalog.json'), 'utf-8'));
  const map = JSON.parse(readFileSync(path.join(ROOT, 'data/regions/goheung/map.json'), 'utf-8'));
  const terrain = JSON.parse(readFileSync(path.join(ROOT, 'data/regions/goheung/terrain.json'), 'utf-8'));
  return {
    region,
    scenario,
    products: catalog.products,
    map,
    terrain,
  };
}

function loadServerSimulationFixture(): SimulationResponse {
  return JSON.parse(
    readFileSync(path.join(ROOT, 'data/replays/goheung_2035_ideal_night_illness.json'), 'utf-8'),
  ) as SimulationResponse;
}

/**
 * Automated Check 3 (UI Test):
 * Strictly verifies that every time and cost rendered on screen equals the server response values.
 * Throws an error immediately if any displayed number diverges from the server result.
 */
function assertDisplayedNumbersMatchServer(
  container: HTMLElement,
  serverResult: SimulationResponse,
  locale: Locale,
): void {
  const totalTimeEl = container.querySelector<HTMLElement>('[data-testid="total-elapsed-seconds"]');
  const totalCostEl = container.querySelector<HTMLElement>('[data-testid="total-cost-krw"]');
  if (!totalTimeEl || !totalCostEl) {
    throw new Error('Summary time/cost elements missing from DOM');
  }

  const expectedTotalTimeText = formatSeconds(serverResult.totalElapsedSeconds, locale);
  const expectedTotalCostText = formatKrw(serverResult.totalCostKrw, locale);

  if (
    Number(totalTimeEl.dataset.rawSeconds) !== serverResult.totalElapsedSeconds ||
    totalTimeEl.textContent?.trim() !== expectedTotalTimeText
  ) {
    throw new Error(
      `Displayed total time ("${totalTimeEl.textContent}") != server totalElapsedSeconds (${expectedTotalTimeText})`,
    );
  }

  if (
    Number(totalCostEl.dataset.rawKrw) !== serverResult.totalCostKrw ||
    totalCostEl.textContent?.trim() !== expectedTotalCostText
  ) {
    throw new Error(
      `Displayed total cost ("${totalCostEl.textContent}") != server totalCostKrw (${expectedTotalCostText})`,
    );
  }

  for (const step of serverResult.steps) {
    const durEl = container.querySelector<HTMLElement>(`[data-testid="step-duration-${step.stepIndex}"]`);
    const costEl = container.querySelector<HTMLElement>(`[data-testid="step-cost-${step.stepIndex}"]`);
    if (!durEl || !costEl) {
      throw new Error(`Step ${step.stepIndex} duration/cost element missing from DOM`);
    }
    const expDur = formatSeconds(step.durationSeconds, locale);
    const expCost = formatKrw(step.costKrw, locale);

    if (Number(durEl.dataset.rawSeconds) !== step.durationSeconds || durEl.textContent?.trim() !== expDur) {
      throw new Error(
        `Step ${step.stepIndex} displayed duration ("${durEl.textContent}") != server (${expDur})`,
      );
    }
    if (Number(costEl.dataset.rawKrw) !== step.costKrw || costEl.textContent?.trim() !== expCost) {
      throw new Error(
        `Step ${step.stepIndex} displayed cost ("${costEl.textContent}") != server (${expCost})`,
      );
    }
  }
}

describe('UI Display Verification (Server-Result Parity & Bilingual Disclosures)', () => {
  it('renders English by default, switches to Korean, opens AI prediction rationale, and matches all server numbers', () => {
    const host = document.createElement('div');
    document.body.appendChild(host);

    const bootstrap = loadBootstrapFixture();
    const serverSim = loadServerSimulationFixture();

    const view = new AppView(host, bootstrap, serverSim, {
      onRunSimulation: async () => {},
    });

    // 1. English default + Post-2027 prediction banner + Simulated Connection + Fact/Plan/Assumption badges
    expect(view.getLocale()).toBe('en');
    const predBtn = host.querySelector<HTMLButtonElement>('[data-testid="prediction-banner-btn"]')!;
    expect(predBtn.textContent).toContain('Post-2027 scenes are AI predictions');

    // Clicking prediction banner opens rationale dialog
    predBtn.click();
    const dlg = host.querySelector<HTMLDialogElement>('#prediction-dialog')!;
    expect(dlg.hasAttribute('open')).toBe(true);
    expect(dlg.textContent).toContain('Why 2035 Goheung is predicted this way');

    const simBadgesEn = host.querySelectorAll('[data-testid="simulated-connection-badge"]');
    expect(simBadgesEn.length).toBe(2);
    expect(simBadgesEn[0].textContent).toBe('Simulated Connection');

    // Verify all displayed numbers in English match server response
    assertDisplayedNumbersMatchServer(host, serverSim, 'en');

    // 2. Toggle to Korean and verify Korean labels + exact server numbers parity
    host.querySelector<HTMLButtonElement>('[data-testid="lang-toggle"]')!.click();
    expect(view.getLocale()).toBe('ko');
    expect(host.querySelector('[data-testid="prediction-banner-btn"]')!.textContent).toContain(
      '2027년 이후는 AI의 예측입니다',
    );
    expect(host.querySelector('[data-testid="simulated-connection-badge"]')!.textContent).toBe('가상 연결');
    expect(host.querySelector('[data-testid="product-card-autonomous_car"]')!.textContent).toContain('계획');
    expect(host.querySelector('[data-testid="product-card-autonomous_car"]')!.textContent).toContain('가정');
    expect(host.querySelector('[data-testid="house-model-legend"]')!.textContent).toContain('모형');

    assertDisplayedNumbersMatchServer(host, serverSim, 'ko');

    // 3. Negative check: tampering with any displayed time or cost MUST fail verification!
    const totalCostDom = host.querySelector<HTMLElement>('[data-testid="total-cost-krw"]')!;
    totalCostDom.textContent = '9,999원';
    expect(() => assertDisplayedNumbersMatchServer(host, serverSim, 'ko')).toThrow(/Displayed total cost/);

    view.dispose();
    host.remove();
  });
});
