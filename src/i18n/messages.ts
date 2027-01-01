import type { components } from '../types';

export type Locale = 'en' | 'ko';
export type LocalizedText = components['schemas']['LocalizedText'];
export type EpistemicBasis = components['schemas']['ProductAvailability']['yearBasis'];

export function pickText(text: LocalizedText | null | undefined, locale: Locale): string {
  if (!text) return '';
  return locale === 'ko' ? text.ko : text.en;
}

export function formatSeconds(sec: number, locale: Locale): string {
  const rounded = Math.round(sec * 10) / 10;
  if (rounded < 60) {
    return locale === 'ko' ? `${rounded}초` : `${rounded}s`;
  }
  const mins = Math.floor(rounded / 60);
  const rem = Math.round((rounded - mins * 60) * 10) / 10;
  const remLabel = Number.isInteger(rem) ? String(rem) : rem.toFixed(1);
  return locale === 'ko' ? `${mins}분 ${remLabel}초 (${rounded}초)` : `${mins}m ${remLabel}s (${rounded}s)`;
}

export function formatClockMmSs(sec: number): string {
  const clamped = Math.max(0, Math.floor(sec));
  const mm = String(Math.floor(clamped / 60)).padStart(2, '0');
  const ss = String(clamped % 60).padStart(2, '0');
  return `${mm}:${ss}`;
}

export function formatKrw(amountKrw: number, locale: Locale): string {
  const formatted = new Intl.NumberFormat(locale === 'ko' ? 'ko-KR' : 'en-US').format(amountKrw);
  return locale === 'ko' ? `${formatted}원` : `${formatted} KRW`;
}

export function basisLabel(basis: EpistemicBasis, locale: Locale): string {
  const table: Record<EpistemicBasis, { en: string; ko: string }> = {
    fact: { en: 'Fact', ko: '사실' },
    plan: { en: 'Plan', ko: '계획' },
    assumption: { en: 'Assumption', ko: '가정' },
  };
  return table[basis][locale];
}

export const UI_STRINGS = {
  en: {
    eyebrow: 'FUTURE RURAL OBSERVATORY · AI JUDGMENT SIMULATION',
    langToggleLabel: '한국어',
    runGeminiBtn: 'Run Village AI',
    replaySavedBtn: 'Replay Saved Run',
    runningStatus: 'Gemini Deciding…',
    playBtn: 'Play',
    pauseBtn: 'Pause',
    restartBtn: 'Restart',
    whyPredictionBtn: 'Why this prediction?',
    closeDialogBtn: 'Close',
    camOverview: 'Town Overview',
    camResident: 'Resident Home (Model)',
    camHospital: 'Goheung General Hospital',
    camFollow: 'Follow Active Unit',
    scenarioSelectorLabel: 'Scenario Condition',
    conditionMobilityLabel: 'Mobility',
    conditionWeatherLabel: 'Weather',
    conditionStandbyLabel: 'Car Standby',
    commonClockTitle: 'Common Simulation Clock (Through ER Handover)',
    commonClockHint: 'Opening the page plays saved results only. Gemini is called only when clicking "Run Village AI".',
    incidentHeader: '02:14 AM · Nocturnal Health Alert (Non-Diagnostic)',
    noDiagnosisNotice: 'No medical diagnosis is made. Shows only the process of receiving safe, timely help.',
    stepsHeader: 'Chronological Village AI Judgment & Action Log',
    productsHeader: '2035 Ideal Product Catalog & Basis',
    osmVerifyHeader: 'Goheung-eup OpenStreetMap Verification',
    totalElapsedLabel: 'Total Elapsed Time (Through Handover)',
    totalCostLabel: 'Total Assistance Cost (Sum)',
    monthlyLivingLabel: 'Est. Monthly Living Cost (2035 Ideal)',
    tokensUsedLabel: 'Gemini Tokens Used',
    sourceLiveGemini: 'Live Gemini Run',
    sourceSavedGemini: 'Saved Gemini Run',
    sourceFixture: 'Test Fixture (Not Gemini)',
    noSavedResultTitle: 'No saved successful Gemini result for this condition yet.',
    noSavedResultHint: 'Click "Run Village AI" to request live Gemini judgment.',
    badgeRejected: 'Rejected by Server',
    badgeRedecided: 'Re-decided after rejection',
    badgeEstimate: 'Estimated (Dry Run)',
    canDoLabel: 'Can do',
    cannotDoLabel: 'Cannot do',
    speedLabel: 'Speed',
    costLabel: '2035 Ideal Cost',
    yearAvailLabel: 'Available from',
    regionalAvailLabel: 'In Goheung',
    sourcesLabel: 'Sources',
    noSourceAssumption: 'Assumption (no external source)',
    houseLegendBadge: 'Residential Houses: Model — driveways linked to OSM roads',
    securityClearedNote: 'Security zones left blank · Coordinates & contour lines hidden',
    footerRoadsLabel: 'Roads & Key Facilities:',
    footerTerrainLabel: 'Terrain (90m):',
    qaBadgePassed: 'Server QA Verified',
    qaBadgeFailed: 'Server QA Violation',
  },
  ko: {
    eyebrow: '미래의 지방 시뮬레이터 · 마을 AI 자율 판단',
    langToggleLabel: 'English',
    runGeminiBtn: '마을 AI 실행',
    replaySavedBtn: '저장된 결과 재생',
    runningStatus: '마을 AI(Gemini) 판단 중…',
    playBtn: '재생',
    pauseBtn: '일시정지',
    restartBtn: '처음부터',
    whyPredictionBtn: '예측 이유 보기',
    closeDialogBtn: '닫기',
    camOverview: '고흥읍 전체 보기',
    camResident: '독거 주민의 집 (모형)',
    camHospital: '고흥종합병원 (응급실)',
    camFollow: '이동 중인 기기 추적',
    scenarioSelectorLabel: '상황 선택',
    conditionMobilityLabel: '거동 조건',
    conditionWeatherLabel: '기상 조건',
    conditionStandbyLabel: '무인차 대기 위치',
    commonClockTitle: '공통 시뮬레이션 시계 (병원 인계 완료까지)',
    commonClockHint: '페이지를 열 때는 저장된 결과만 재생하며, "마을 AI 실행"을 눌렀을 때만 Gemini를 호출합니다.',
    incidentHeader: '새벽 02:14 · 몸 상태 이상 알림 (병명 진단 없음)',
    noDiagnosisNotice: '병을 진단하는 말은 하지 않으며, 도움을 받는 과정만 보여 줍니다.',
    stepsHeader: '마을 AI 시간순 판단·행동 기록 (거부 및 재판단 포함)',
    productsHeader: '2035년 이상 버전 제품 목록 및 근거 구분',
    osmVerifyHeader: '고흥읍 OpenStreetMap 실제 자료 확인표',
    totalElapsedLabel: '전체 걸린 시간 (응급실 인계 완료까지)',
    totalCostLabel: '전체 비용 (각 비용의 합)',
    monthlyLivingLabel: '이곳에서 한 달 사는 데 드는 돈 (2035 이상)',
    tokensUsedLabel: '사용 토큰',
    sourceLiveGemini: '실시간 Gemini 실행',
    sourceSavedGemini: '저장된 실제 Gemini 결과',
    sourceFixture: '테스트 픽스처 (Gemini 아님)',
    noSavedResultTitle: '이 상황에 저장된 성공 결과가 없습니다.',
    noSavedResultHint: '"마을 AI 실행"을 눌러 실제 Gemini 판단을 실행할 수 있습니다.',
    badgeRejected: '서버 거부',
    badgeRedecided: '거부 후 재판단',
    badgeEstimate: '예상 시간·비용 조회',
    canDoLabel: '할 수 있는 일',
    cannotDoLabel: '못 하는 일',
    speedLabel: '속도',
    costLabel: '2035 이상 버전 비용',
    yearAvailLabel: '사용 가능 연도',
    regionalAvailLabel: '고흥 적용 여부',
    sourcesLabel: '출처',
    noSourceAssumption: '가정 (출처 없음)',
    houseLegendBadge: '일반 주택: 모형 — 실제 도로망 연결 진입로 포함',
    securityClearedNote: '보안시설 구역 비움 · 좌표 및 등고선 미표시',
    footerRoadsLabel: '길·주요시설 출처:',
    footerTerrainLabel: '지형(90m) 출처:',
    qaBadgePassed: '서버 자동 검증 통과',
    qaBadgeFailed: '서버 검증 실패',
  },
} as const;
