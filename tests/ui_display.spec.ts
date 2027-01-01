import { readFileSync } from 'node:fs';
import path from 'node:path';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { components } from '../src/types';
import { formatKrw, formatSeconds, type Locale } from '../src/i18n/messages';
import { mountSimulatorApp } from '../src/main';
import { AppView } from '../src/ui/AppView';

type BootstrapResponse = components['schemas']['BootstrapResponse'];
type ScenarioConfig = components['schemas']['ScenarioConfig'];
type ScenarioSummaryItem = components['schemas']['ScenarioSummaryItem'];
type SimulationResponse = components['schemas']['SimulationResponse'];
type WorldData = components['schemas']['WorldData'];

const ROOT = path.resolve(__dirname, '..');

function loadBootstrapFixture(savedMorning: SimulationResponse): BootstrapResponse {
  const world = JSON.parse(
    readFileSync(path.join(ROOT, 'data/worlds/goheung/2035-ideal.json'), 'utf-8'),
  ) as WorldData;
  const region = JSON.parse(readFileSync(path.join(ROOT, 'data/regions/goheung/region.json'), 'utf-8'));
  const scenario = JSON.parse(
    readFileSync(path.join(ROOT, 'data/scenarios/goheung_2035_ideal_night_a.json'), 'utf-8'),
  ) as ScenarioConfig;
  const map = JSON.parse(readFileSync(path.join(ROOT, 'data/regions/goheung/map.json'), 'utf-8'));
  const terrain = JSON.parse(readFileSync(path.join(ROOT, 'data/regions/goheung/terrain.json'), 'utf-8'));
  const availableScenarios: ScenarioSummaryItem[] = [
    {
      scenarioId: scenario.scenarioId,
      conditionCode: scenario.conditionCode,
      conditionBadge: scenario.conditionBadge,
      mobilitySummary: scenario.conditions.mobilitySummary,
      weatherSummary: scenario.conditions.weatherSummary,
      carStandbyLabel: scenario.conditions.carStandby.label,
      hasSavedReplay: true,
    },
  ];
  return {
    world,
    region,
    scenario,
    availableScenarios,
    products: world.products,
    map,
    terrain,
    activeMomentId: 'morning',
    savedMorningReplay: savedMorning,
    savedReplay: null,
  };
}

function loadMorningReplayFixture(): SimulationResponse {
  return JSON.parse(
    readFileSync(path.join(ROOT, 'data/replays/goheung_2035_ideal_morning.json'), 'utf-8'),
  ) as SimulationResponse;
}

/**
 * Automated Check: Fail if ending / outcome is visible on the first screen (`t = 0`).
 */
function assertNoOutcomeOnFirstScreen(
  container: HTMLElement,
  serverResult: SimulationResponse,
  locale: Locale,
): void {
  if (
    container.querySelector('[data-testid="closing-message"]') ||
    container.querySelector('[data-testid="moment-complete-card"]')
  ) {
    throw new Error('Ending / outcome card was rendered on the first screen before playback finished!');
  }
  const closingText = locale === 'ko' ? serverResult.closingMessage.ko : serverResult.closingMessage.en;
  if (closingText && container.textContent?.includes(closingText)) {
    throw new Error(`Closing ending text ("${closingText}") leaked onto the first screen!`);
  }
  for (const step of serverResult.steps) {
    if (step.startSec > 0.5 && container.querySelector(`[data-step-card="${step.stepIndex}"]`)) {
      throw new Error(`Future step ${step.stepIndex} (startSec=${step.startSec}s) was revealed prematurely at t=0!`);
    }
  }
}

/**
 * Automated Check: Fail if any displayed time or cost diverges from server-calculated values.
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

function assertNoGeminiCallOnDefaultLoadOrReplay(calls: Array<{ url: string; method: string }>): void {
  const liveCalls = calls.filter(
    (c) => c.url.includes('/api/simulate') || c.url.includes('/api/simulate-moment'),
  );
  if (liveCalls.length > 0) {
    throw new Error(
      `Opening the page or replaying default day triggered ${liveCalls.length} Gemini call(s)!`,
    );
  }
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe('Step 7 Morning Experience UI (No First-Screen Spoilers, 3-Tab Separation, Saved-Only Load & Server Parity)', () => {
  it('hides ending on first screen, separates 3 tabs cleanly, switches EN/KO, and matches all server numbers once completed', () => {
    const host = document.createElement('div');
    document.body.appendChild(host);

    const morningSim: SimulationResponse = {
      ...loadMorningReplayFixture(),
      decisionLog: [
        {
          seq: 1,
          turn: 1,
          commonClockSec: 0,
          entryType: 'rejected',
          toolName: 'dispatch_product_action',
          summary: {
            en: 'Rejected autonomous_tractor.transport_person',
            ko: '행동 거부됨 (autonomous_tractor.transport_person)',
          },
          detail: 'Autonomous farm machine cannot transport a person.',
          isRedecisionAfterRejection: false,
          linkedStepIndex: null,
        },
        {
          seq: 2,
          turn: 2,
          commonClockSec: 0,
          entryType: 'accepted',
          toolName: 'dispatch_product_action',
          summary: {
            en: 'Dispatched autonomous_tractor.till_field',
            ko: '자율 농기계 실행: 밭 갈기',
          },
          detail: '222.0s',
          isRedecisionAfterRejection: true,
          linkedStepIndex: 1,
        },
      ],
    };
    const bootstrap = loadBootstrapFixture(morningSim);

    const view = new AppView(host, bootstrap, morningSim, {
      onSelectChoice: async () => {},
      onAskQuestion: async () => {},
      onRunLiveGemini: async () => {},
    });
    view.pause();

    // 1. First screen check: English default, arrival intro present, NO ending/outcome visible at t=0!
    expect(view.getLocale()).toBe('en');
    expect(host.querySelector('[data-testid="arrival-headline"]')!.textContent).toContain('Goheung, 2035');
    assertNoOutcomeOnFirstScreen(host, morningSim, 'en');

    // Negative check: injecting closingMessage onto first screen MUST fail our automated check!
    const fakeLeak = document.createElement('div');
    fakeLeak.dataset.testid = 'closing-message';
    host.appendChild(fakeLeak);
    expect(() => assertNoOutcomeOnFirstScreen(host, morningSim, 'en')).toThrow(/rendered on the first screen/);
    fakeLeak.remove();

    // 2. AI log, Gantt schedule, and OSM table MUST NOT be visible in Tab 1 ('My Day') or Tab 2 ('Village Tech & Costs')!
    expect(host.querySelector('[data-testid="chronological-log"]')).toBeNull();
    expect(host.querySelector('[data-testid="gantt-schedule"]')).toBeNull();
    expect(host.querySelector('[data-testid="osm-verification-table"]')).toBeNull();

    // Switch to Tab 2: shows temporary human-authored notice + all 5 products from 2035-ideal.json
    host.querySelector<HTMLButtonElement>('[data-testid="tab-tech-cost"]')!.click();
    expect(host.querySelector('[data-testid="world-temp-badge"]')!.textContent).toContain('Temporary');
    expect(host.querySelector('[data-testid="product-card-autonomous_tractor"]')).not.toBeNull();
    expect(host.querySelector('[data-testid="chronological-log"]')).toBeNull();

    // Switch to Tab 3: shows AI decision/rejection/re-decision log, Gantt schedule, model/date badge, and OSM table!
    host.querySelector<HTMLButtonElement>('[data-testid="tab-ai-sources"]')!.click();
    expect(host.querySelector('[data-testid="gantt-schedule"]')).not.toBeNull();
    expect(host.querySelector('[data-testid="osm-verification-table"]')).not.toBeNull();
    const logEl = host.querySelector<HTMLElement>('[data-testid="chronological-log"]')!;
    const rejEl = logEl.querySelector<HTMLElement>('[data-testid^="decision-rejected-"]')!;
    const redecEl = logEl.querySelector<HTMLElement>('[data-testid="redecision-badge"]')!;
    expect(rejEl.compareDocumentPosition(redecEl) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();

    // 3. Return to Tab 1, advance clock to end of morning -> outcome & server numbers appear and match 100%!
    host.querySelector<HTMLButtonElement>('[data-testid="tab-my-day"]')!.click();
    view.setClock(morningSim.totalElapsedSeconds);
    expect(host.querySelector('[data-testid="closing-message"]')).not.toBeNull();
    assertDisplayedNumbersMatchServer(host, morningSim, 'en');

    // 4. Toggle to Korean, check prediction dialog & Korean parity
    host.querySelector<HTMLButtonElement>('[data-testid="lang-toggle"]')!.click();
    expect(view.getLocale()).toBe('ko');
    expect(host.querySelector('[data-testid="arrival-headline"]')!.textContent).toContain('2035년 고흥');
    const predBtn = host.querySelector<HTMLButtonElement>('[data-testid="prediction-banner-btn"]')!;
    expect(predBtn.textContent).toContain('2027년 이후는 AI의 예측입니다');
    predBtn.click();
    expect(host.querySelector<HTMLDialogElement>('#prediction-dialog')!.hasAttribute('open')).toBe(true);

    assertDisplayedNumbersMatchServer(host, morningSim, 'ko');

    // Negative check: tampering with displayed cost MUST throw!
    host.querySelector<HTMLElement>('[data-testid="total-cost-krw"]')!.textContent = '99,999원';
    expect(() => assertDisplayedNumbersMatchServer(host, morningSim, 'ko')).toThrow(/Displayed total cost/);

    view.dispose();
    host.remove();
  });

  it('opening the page and replaying the default morning choice NEVER calls Gemini; asking a direct question DOES call it', async () => {
    const host = document.createElement('div');
    document.body.appendChild(host);

    const recordedCalls: Array<{ url: string; method: string }> = [];
    const morningSim = loadMorningReplayFixture();
    const bootstrap = loadBootstrapFixture(morningSim);

    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const method = (init?.method || 'GET').toUpperCase();
        recordedCalls.push({ url, method });

        if (url.startsWith('/api/bootstrap')) {
          return new Response(JSON.stringify(bootstrap), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          });
        }
        if (url === '/api/simulate-moment' && method === 'POST') {
          return new Response(JSON.stringify({ ...morningSim, executionSource: 'live_gemini' }), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          });
        }
        return new Response('Not Found', { status: 404 });
      }),
    );

    // 1. Open page -> ZERO Gemini calls
    const { view } = await mountSimulatorApp(host, { enable3d: false });
    assertNoGeminiCallOnDefaultLoadOrReplay(recordedCalls);
    expect(recordedCalls.length).toBe(1);

    // 2. Click default morning choice -> replays saved run, STILL ZERO Gemini calls!
    host.querySelector<HTMLButtonElement>('[data-testid="choice-btn-morning_till_and_inspect"]')!.click();
    assertNoGeminiCallOnDefaultLoadOrReplay(recordedCalls);

    // Negative guard verification
    expect(() =>
      assertNoGeminiCallOnDefaultLoadOrReplay([
        ...recordedCalls,
        { url: '/api/simulate-moment', method: 'POST' },
      ]),
    ).toThrow(/triggered 1 Gemini call/);

    // 3. Submit a direct question -> explicitly calls POST /api/simulate-moment!
    const qInput = host.querySelector<HTMLInputElement>('[data-testid="question-input"]')!;
    qInput.value = '농기계가 밭을 가는 동안 모종도 드론으로 받을 수 있어?';
    qInput.dispatchEvent(new Event('input', { bubbles: true }));
    host.querySelector<HTMLFormElement>('#question-form-el')!.dispatchEvent(
      new Event('submit', { bubbles: true, cancelable: true }),
    );

    await vi.waitFor(() => {
      expect(recordedCalls.filter((c) => c.url === '/api/simulate-moment').length).toBe(1);
    });

    view.dispose();
    host.remove();
  });
});
