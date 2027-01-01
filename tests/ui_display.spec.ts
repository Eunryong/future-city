import { existsSync, readFileSync } from 'node:fs';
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

const ROOT = path.resolve(__dirname, '..');

function loadScenarioJson(scenarioId: string): ScenarioConfig {
  return JSON.parse(
    readFileSync(path.join(ROOT, `data/scenarios/${scenarioId}.json`), 'utf-8'),
  ) as ScenarioConfig;
}

function loadAvailableScenarios(): ScenarioSummaryItem[] {
  return ['goheung_2035_ideal_night_a', 'goheung_2035_ideal_night_b', 'goheung_2035_ideal_night_c'].map(
    (id) => {
      const sc = loadScenarioJson(id);
      const replayExists = existsSync(path.join(ROOT, `data/replays/${id}.json`));
      return {
        scenarioId: sc.scenarioId,
        conditionCode: sc.conditionCode,
        conditionBadge: sc.conditionBadge,
        mobilitySummary: sc.conditions.mobilitySummary,
        weatherSummary: sc.conditions.weatherSummary,
        carStandbyLabel: sc.conditions.carStandby.label,
        hasSavedReplay: replayExists,
      };
    },
  );
}

function buildMockSimulationFixture(scenarioId = 'goheung_2035_ideal_night_a'): SimulationResponse {
  const replayPath = path.join(ROOT, `data/replays/${scenarioId}.json`);
  if (existsSync(replayPath)) {
    return JSON.parse(readFileSync(replayPath, 'utf-8')) as SimulationResponse;
  }

  return {
    scenarioId,
    conditionCode: 'A',
    regionId: 'goheung',
    year: 2035,
    versionMode: 'ideal',
    executionSource: 'saved_gemini_replay',
    savedFromLiveGemini: true,
    modelUsed: 'gemini-helium',
    executedAtDate: '2027-01-02',
    executedAtIso: '2027-01-02T00:30:00+09:00',
    tokenUsage: {
      inputTokens: 3200,
      outputTokens: 640,
      thoughtTokens: 180,
      totalTokens: 4020,
      turnCount: 4,
    },
    fallbackReason: null,
    incidentSummary: {
      en: 'Night body-state shift detected on the solo resident wrist watch; coordinating safe assistance.',
      ko: '심야 독거 주민의 손목 시계에서 몸 상태 변화 알림이 감지되어 안전한 도움 절차를 조율합니다.',
    },
    closingMessage: {
      en: 'Emergency room handover at Goheung General Hospital is complete.',
      ko: '고흥종합병원 응급실 인계까지 안전하게 완료되었습니다.',
    },
    steps: [
      {
        stepIndex: 1,
        kind: 'product_action',
        actorId: 'health_watch',
        actorLabel: { en: 'Health Monitoring Watch', ko: '건강 시계' },
        actionId: 'detect_vital_anomaly',
        actionLabel: { en: 'Detect vital-sign shift', ko: '생체 이상 신호 감지' },
        isSimulatedConnection: false,
        connectionBadge: null,
        assumptionBadge: null,
        assumptionNote: null,
        startSec: 0,
        endSec: 5,
        durationSeconds: 5,
        distanceMeters: 0,
        costKrw: 0,
        fromLabel: { en: 'Resident Home (Model)', ko: '주민의 집 (모형)' },
        toLabel: { en: 'Goheung Village AI Hub', ko: '고흥 마을 AI 관제' },
        path3d: [[0, 0, 0]],
        reason: { en: 'Biosignal shift detected.', ko: '생체 신호 변화 감지.' },
        messageToResident: { en: 'Connecting Village AI support.', ko: '마을 AI 도움 체계를 연결합니다.' },
      },
      {
        stepIndex: 2,
        kind: 'medical_contact',
        actorId: 'medical_119',
        actorLabel: { en: '119 Emergency Dispatch', ko: '119 구급상황실' },
        actionId: '119',
        actionLabel: { en: 'Connect with 119 Emergency Dispatch', ko: '119 구급상황실 연결' },
        isSimulatedConnection: true,
        connectionBadge: { en: 'Simulated Connection', ko: '가상 연결' },
        assumptionBadge: null,
        assumptionNote: null,
        startSec: 5,
        endSec: 17,
        durationSeconds: 12,
        distanceMeters: 0,
        costKrw: 0,
        fromLabel: { en: 'Resident Home (Model)', ko: '주민의 집 (모형)' },
        toLabel: { en: '119 Emergency Dispatch', ko: '119 구급상황실' },
        path3d: [
          [0, 0, 0],
          [10, 0, 10],
        ],
        reason: { en: 'Request 119 transport authorization.', ko: '119 연결 및 이송 방식 확인.' },
        messageToResident: { en: 'Connected to 119 dispatch.', ko: '119 구급상황실과 연결했습니다.' },
      },
      {
        stepIndex: 3,
        kind: 'medical_contact',
        actorId: 'medical_on_call_staff',
        actorLabel: { en: 'On-Call Medical Staff', ko: '고흥종합병원 당직 의료진' },
        actionId: 'on_call_staff',
        actionLabel: { en: 'Connect with On-Call Medical Staff', ko: '고흥종합병원 당직 의료진 연결' },
        isSimulatedConnection: true,
        connectionBadge: { en: 'Simulated Connection', ko: '가상 연결' },
        assumptionBadge: null,
        assumptionNote: null,
        startSec: 6,
        endSec: 20,
        durationSeconds: 14,
        distanceMeters: 0,
        costKrw: 0,
        fromLabel: { en: 'Resident Home (Model)', ko: '주민의 집 (모형)' },
        toLabel: { en: 'Goheung General Hospital', ko: '고흥종합병원' },
        path3d: [
          [0, 0, 0],
          [10, 0, 10],
        ],
        reason: { en: 'Pre-notify ER team to shorten handover.', ko: '병원 인계 시간 단축을 위한 사전 알림.' },
        messageToResident: { en: 'Hospital staff are preparing.', ko: '당직 의료진이 인계를 준비하고 있습니다.' },
      },
      {
        stepIndex: 4,
        kind: 'product_action',
        actorId: 'autonomous_car',
        actorLabel: { en: 'Autonomous Shuttle Car', ko: '무인차' },
        actionId: 'pickup_at_home',
        actionLabel: { en: 'Drive to resident driveway', ko: '주민 집 앞 도착' },
        isSimulatedConnection: false,
        connectionBadge: null,
        assumptionBadge: null,
        assumptionNote: null,
        startSec: 7,
        endSec: 102.7,
        durationSeconds: 95.7,
        distanceMeters: 876.91,
        costKrw: 1084,
        fromLabel: { en: 'Goheung Town Hub', ko: '고흥읍 거점' },
        toLabel: { en: 'Resident Driveway', ko: '주민 집 진입로 앞' },
        path3d: [
          [0, 0, 0],
          [20, 0, 20],
        ],
        reason: { en: 'Dispatch vehicle immediately.', ko: '무인차를 즉시 호출합니다.' },
        messageToResident: { en: 'An autonomous car is heading to your home.', ko: '무인차가 집 앞으로 이동 중입니다.' },
      },
      {
        stepIndex: 5,
        kind: 'product_action',
        actorId: 'home_robot',
        actorLabel: { en: 'Home Helper Robot', ko: '가정용 로봇' },
        actionId: 'assist_walking',
        actionLabel: { en: 'Timed walking support to driveway', ko: '차량 도착 시각 맞춤 부축 이동' },
        isSimulatedConnection: false,
        connectionBadge: null,
        assumptionBadge: null,
        assumptionNote: null,
        startSec: 74.2,
        endSec: 102.7,
        durationSeconds: 28.5,
        distanceMeters: 16.4,
        costKrw: 0,
        fromLabel: { en: 'Resident Home Interior (Model)', ko: '주민의 집 안 (모형)' },
        toLabel: { en: 'Resident Driveway Handoff Point', ko: '주민의 집 진입로' },
        path3d: [
          [0, 0, 0],
          [5, 0, 5],
        ],
        reason: { en: 'Timed walkout so resident waits 0s outside.', ko: '밤에 밖에서 기다리지 않도록 차량 도착에 맞춰 이동.' },
        messageToResident: { en: 'Step out right as the vehicle arrives.', ko: '차량 도착 시각에 맞춰 이동합니다.' },
      },
      {
        stepIndex: 6,
        kind: 'product_action',
        actorId: 'autonomous_car',
        actorLabel: { en: 'Autonomous Shuttle Car', ko: '무인차' },
        actionId: 'transport_to_hospital',
        actionLabel: { en: 'Road transfer to Goheung General Hospital', ko: '고흥종합병원 도로 이송' },
        isSimulatedConnection: false,
        connectionBadge: null,
        assumptionBadge: null,
        assumptionNote: null,
        startSec: 102.7,
        endSec: 215.2,
        durationSeconds: 112.5,
        distanceMeters: 980.4,
        costKrw: 1117,
        fromLabel: { en: 'Resident Driveway', ko: '주민 집 진입로 앞' },
        toLabel: { en: 'Goheung General Hospital', ko: '고흥종합병원' },
        path3d: [
          [20, 0, 20],
          [50, 0, 50],
        ],
        reason: { en: 'Depart without waiting for non-essential items.', ko: '지체 없이 병원으로 즉시 출발합니다.' },
        messageToResident: { en: 'Heading to Goheung General Hospital.', ko: '고흥종합병원으로 이동합니다.' },
      },
      {
        stepIndex: 7,
        kind: 'hospital_handover',
        actorId: 'hospital_handover',
        actorLabel: { en: 'Goheung General Hospital', ko: '고흥종합병원' },
        actionId: 'er_handover_pre_notified',
        actionLabel: { en: 'Emergency room handover (shortened)', ko: '응급실 의료진 인계 (사전 알림 단축)' },
        isSimulatedConnection: true,
        connectionBadge: { en: 'Simulated Connection', ko: '가상 연결' },
        assumptionBadge: 'assumption',
        assumptionNote: {
          en: 'Assumed shortened handover time with advance notice.',
          ko: '당직 의료진 사전 알림 시 단축된 인계 시간(가정).',
        },
        startSec: 215.2,
        endSec: 260.2,
        durationSeconds: 45,
        distanceMeters: 0,
        costKrw: 0,
        fromLabel: { en: 'Goheung General Hospital', ko: '고흥종합병원' },
        toLabel: { en: 'Goheung General Hospital', ko: '고흥종합병원' },
        path3d: [[50, 0, 50]],
        reason: { en: 'Pre-notified ER handover.', ko: '사전 알림 완료로 신속 인계.' },
        messageToResident: { en: 'Handover completed.', ko: '응급실 인계를 마쳤습니다.' },
      },
    ],
    rejectedAttempts: [
      {
        turn: 2,
        commonClockSec: 8,
        toolName: 'dispatch_product_action',
        rawArguments: { product_id: 'delivery_drone', action_id: 'deliver_relief_kit' },
        reason:
          'Rejected non-essential action deliver_relief_kit: delaying departure by 94.4 seconds (이 행동을 하면 병원 출발이 94.4초 늦어집니다).',
      },
    ],
    decisionLog: [
      {
        seq: 1,
        turn: 1,
        commonClockSec: 5,
        entryType: 'accepted',
        toolName: 'contact_medical_help',
        summary: { en: 'Connected 119 (Simulated)', ko: '119 구급상황실 연결(가상 연결)' },
        detail: '[5.0s -> 17.0s]',
        isRedecisionAfterRejection: false,
        linkedStepIndex: 2,
      },
      {
        seq: 2,
        turn: 1,
        commonClockSec: 6,
        entryType: 'accepted',
        toolName: 'contact_medical_help',
        summary: { en: 'Alerted on-call staff', ko: '당직 의료진 사전 알림' },
        detail: '[6.0s -> 20.0s]',
        isRedecisionAfterRejection: false,
        linkedStepIndex: 3,
      },
      {
        seq: 3,
        turn: 1,
        commonClockSec: 7,
        entryType: 'accepted',
        toolName: 'dispatch_product_action',
        summary: { en: 'Dispatched autonomous_car.pickup_at_home', ko: '무인차 호출' },
        detail: '95.7s',
        isRedecisionAfterRejection: false,
        linkedStepIndex: 4,
      },
      {
        seq: 4,
        turn: 2,
        commonClockSec: 8,
        entryType: 'rejected',
        toolName: 'dispatch_product_action',
        summary: {
          en: 'Rejected delivery_drone.deliver_relief_kit',
          ko: '행동 거부됨 (delivery_drone.deliver_relief_kit)',
        },
        detail:
          'Rejected non-essential action deliver_relief_kit: delaying departure by 94.4 seconds (이 행동을 하면 병원 출발이 94.4초 늦어집니다).',
        isRedecisionAfterRejection: false,
        linkedStepIndex: null,
      },
      {
        seq: 5,
        turn: 3,
        commonClockSec: 8,
        entryType: 'accepted',
        toolName: 'dispatch_product_action',
        summary: { en: 'Dispatched home_robot.assist_walking', ko: '가정용 로봇 부축 이동' },
        detail: '28.5s',
        isRedecisionAfterRejection: true,
        linkedStepIndex: 5,
      },
      {
        seq: 6,
        turn: 3,
        commonClockSec: 9,
        entryType: 'accepted',
        toolName: 'dispatch_product_action',
        summary: { en: 'Dispatched autonomous_car.transport_to_hospital', ko: '무인차 병원 이송' },
        detail: '112.5s',
        isRedecisionAfterRejection: false,
        linkedStepIndex: 6,
      },
      {
        seq: 7,
        turn: 4,
        commonClockSec: 260.2,
        entryType: 'accepted',
        toolName: 'finish_assistance',
        summary: { en: 'Completed hospital handover', ko: '응급실 인계 완료' },
        detail: '45.0s',
        isRedecisionAfterRejection: false,
        linkedStepIndex: 7,
      },
    ],
    totalElapsedSeconds: 260.2,
    totalCostKrw: 2201,
    handoverDurationSeconds: 45,
    onCallPreNotified: true,
    qaSummary: {
      allPassed: true,
      capabilitiesValid: true,
      trajectoriesValid: true,
      housesOffRoadsValid: true,
      commonClockValid: true,
      noMedicalDiagnosisValid: true,
      nonEssentialNoDelayValid: true,
      connected119BeforeMoveValid: true,
      conditionRulesValid: true,
      handoverSpeedupValid: true,
      residentNoOutdoorWaitValid: true,
      violations: [],
    },
  };
}

function loadBootstrapFixture(
  scenarioId = 'goheung_2035_ideal_night_a',
  savedReplay: SimulationResponse | null = null,
): BootstrapResponse {
  const region = JSON.parse(readFileSync(path.join(ROOT, 'data/regions/goheung/region.json'), 'utf-8'));
  const scenario = loadScenarioJson(scenarioId);
  const catalog = JSON.parse(readFileSync(path.join(ROOT, 'data/products/catalog.json'), 'utf-8'));
  const map = JSON.parse(readFileSync(path.join(ROOT, 'data/regions/goheung/map.json'), 'utf-8'));
  const terrain = JSON.parse(readFileSync(path.join(ROOT, 'data/regions/goheung/terrain.json'), 'utf-8'));
  return {
    region,
    scenario,
    availableScenarios: loadAvailableScenarios(),
    products: catalog.products,
    map,
    terrain,
    savedReplay,
  };
}

/**
 * Automated Check 3 (UI Test):
 * Strictly verifies that every time and cost rendered on screen equals the server response values.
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

/**
 * Automated Check [6.5]:
 * Fails immediately if opening the page or switching scenarios calls POST /api/simulate (Gemini).
 */
function assertNoGeminiCallWithoutExplicitClick(calls: Array<{ url: string; method: string }>): void {
  const liveCalls = calls.filter((c) => c.url.includes('/api/simulate'));
  if (liveCalls.length > 0) {
    throw new Error(
      `Opening the page or switching scenarios triggered ${liveCalls.length} Gemini call(s) to /api/simulate!`,
    );
  }
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe('UI Display Verification (A/B/C Selector, Saved-Only Page Open, Chronological Rejections & Server Parity)', () => {
  it('renders English by default, switches to Korean, shows chronological rejection + re-decision, and matches server numbers', () => {
    const host = document.createElement('div');
    document.body.appendChild(host);

    const serverSim = buildMockSimulationFixture('goheung_2035_ideal_night_a');
    const bootstrap = loadBootstrapFixture('goheung_2035_ideal_night_a', serverSim);

    const view = new AppView(host, bootstrap, serverSim, {
      onSelectScenario: async () => {},
      onRunLiveGemini: async () => {},
      onReplaySaved: async () => {},
    });

    // 1. English default + Post-2027 prediction banner + A/B/C tabs + model & date badge
    expect(view.getLocale()).toBe('en');
    expect(host.querySelector('[data-testid="scenario-tab-A"]')).not.toBeNull();
    expect(host.querySelector('[data-testid="scenario-tab-B"]')).not.toBeNull();
    expect(host.querySelector('[data-testid="scenario-tab-C"]')).not.toBeNull();

    const sourceBadge = host.querySelector('[data-testid="execution-source-badge"]')!;
    expect(sourceBadge.textContent).toContain(serverSim.modelUsed);
    if (serverSim.executedAtDate) {
      expect(sourceBadge.textContent).toContain(serverSim.executedAtDate);
    }

    const predBtn = host.querySelector<HTMLButtonElement>('[data-testid="prediction-banner-btn"]')!;
    expect(predBtn.textContent).toContain('Post-2027 scenes are AI predictions');

    predBtn.click();
    const dlg = host.querySelector<HTMLDialogElement>('#prediction-dialog')!;
    expect(dlg.hasAttribute('open')).toBe(true);
    expect(dlg.textContent).toContain('Why 2035 Goheung is predicted this way');

    const simBadgesEn = host.querySelectorAll('[data-testid="simulated-connection-badge"]');
    expect(simBadgesEn.length).toBeGreaterThanOrEqual(2);
    expect(simBadgesEn[0].textContent).toBe('Simulated Connection');

    assertDisplayedNumbersMatchServer(host, serverSim, 'en');

    // 2. Verify chronological order: if there is a rejected entry followed by a re-decision, rejected appears earlier in DOM
    if (serverSim.decisionLog.some((d) => d.entryType === 'rejected') && serverSim.decisionLog.some((d) => d.isRedecisionAfterRejection)) {
      const logEl = host.querySelector<HTMLElement>('[data-testid="chronological-log"]')!;
      const rejectedCard = logEl.querySelector<HTMLElement>('[data-testid^="decision-rejected-"]')!;
      const redecidedBadge = logEl.querySelector<HTMLElement>('[data-testid="redecision-badge"]')!;
      expect(rejectedCard).not.toBeNull();
      expect(redecidedBadge).not.toBeNull();
      const rel = rejectedCard.compareDocumentPosition(redecidedBadge);
      expect(rel & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    }

    // 3. Toggle to Korean and verify Korean labels + exact server numbers parity
    host.querySelector<HTMLButtonElement>('[data-testid="lang-toggle"]')!.click();
    expect(view.getLocale()).toBe('ko');
    expect(host.querySelector('[data-testid="prediction-banner-btn"]')!.textContent).toContain(
      '2027년 이후는 AI의 예측입니다',
    );
    expect(host.querySelector('[data-testid="run-gemini-btn"]')!.textContent).toContain('마을 AI 실행');
    expect(host.querySelector('[data-testid="simulated-connection-badge"]')!.textContent).toBe('가상 연결');
    expect(host.querySelector('[data-testid="product-card-autonomous_car"]')!.textContent).toContain('계획');
    expect(host.querySelector('[data-testid="product-card-autonomous_car"]')!.textContent).toContain('가정');
    expect(host.querySelector('[data-testid="house-model-legend"]')!.textContent).toContain('모형');

    assertDisplayedNumbersMatchServer(host, serverSim, 'ko');

    // 4. Negative check: tampering with any displayed time or cost MUST fail verification!
    const totalCostDom = host.querySelector<HTMLElement>('[data-testid="total-cost-krw"]')!;
    totalCostDom.textContent = '9,999원';
    expect(() => assertDisplayedNumbersMatchServer(host, serverSim, 'ko')).toThrow(/Displayed total cost/);

    view.dispose();
    host.remove();
  });

  it('opening the page and switching A/B/C scenarios NEVER calls Gemini (/api/simulate); clicking Run Village AI DOES call it', async () => {
    const host = document.createElement('div');
    document.body.appendChild(host);

    const recordedCalls: Array<{ url: string; method: string }> = [];
    const simA = buildMockSimulationFixture('goheung_2035_ideal_night_a');
    const simB = buildMockSimulationFixture('goheung_2035_ideal_night_b');
    const simC = buildMockSimulationFixture('goheung_2035_ideal_night_c');

    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        const method = (init?.method || 'GET').toUpperCase();
        recordedCalls.push({ url, method });

        if (url.startsWith('/api/bootstrap')) {
          const parsed = new URL(url, 'http://localhost');
          const sid = parsed.searchParams.get('scenarioId') || 'goheung_2035_ideal_night_a';
          const saved = sid.endsWith('_b') ? simB : sid.endsWith('_c') ? simC : simA;
          return new Response(JSON.stringify(loadBootstrapFixture(sid, saved)), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          });
        }
        if (url === '/api/simulate' && method === 'POST') {
          return new Response(JSON.stringify({ ...simA, executionSource: 'live_gemini' }), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          });
        }
        return new Response('Not Found', { status: 404 });
      }),
    );

    // 1. Mount page -> ONLY GET /api/bootstrap may run; ZERO Gemini calls!
    const { view } = await mountSimulatorApp(host, { enable3d: false });
    assertNoGeminiCallWithoutExplicitClick(recordedCalls);
    expect(recordedCalls.length).toBe(1);
    expect(recordedCalls[0].url).toContain('/api/bootstrap');

    // 2. Switch to Scenario B and Scenario C -> STILL ZERO Gemini calls!
    host.querySelector<HTMLButtonElement>('[data-testid="scenario-tab-B"]')!.click();
    await vi.waitFor(() => {
      expect(host.querySelector('[data-testid="active-condition-badge"]')!.textContent).toContain('B');
      expect(host.querySelector<HTMLButtonElement>('[data-testid="scenario-tab-C"]')!.disabled).toBe(false);
    });
    assertNoGeminiCallWithoutExplicitClick(recordedCalls);

    host.querySelector<HTMLButtonElement>('[data-testid="scenario-tab-C"]')!.click();
    await vi.waitFor(() => {
      expect(host.querySelector('[data-testid="active-condition-badge"]')!.textContent).toContain('C');
      expect(host.querySelector<HTMLButtonElement>('[data-testid="run-gemini-btn"]')!.disabled).toBe(false);
    });
    expect(recordedCalls.length).toBe(3);
    assertNoGeminiCallWithoutExplicitClick(recordedCalls);

    // Negative check on our guard: if /api/simulate had been called on page open, guard MUST fail!
    expect(() =>
      assertNoGeminiCallWithoutExplicitClick([
        ...recordedCalls,
        { url: '/api/simulate', method: 'POST' },
      ]),
    ).toThrow(/triggered 1 Gemini call/);

    // 3. Clicking "Run Village AI" explicitly calls POST /api/simulate once!
    host.querySelector<HTMLButtonElement>('[data-testid="run-gemini-btn"]')!.click();
    await vi.waitFor(() => {
      expect(recordedCalls.filter((c) => c.url === '/api/simulate' && c.method === 'POST').length).toBe(1);
    });

    view.dispose();
    host.remove();
  });
});
