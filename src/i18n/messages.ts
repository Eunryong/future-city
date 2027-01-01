import type { components } from '../types';

export type Locale = 'en' | 'ko';
export type LocalizedText = components['schemas']['LocalizedText'];
export type EpistemicBasis = components['schemas']['ProductAvailability']['yearBasis'];

export function pickText(text: LocalizedText | null | undefined, locale: Locale): string {
  if (!text) return '';
  return locale === 'ko' ? text.ko : text.en;
}

/**
 * Formats server-computed seconds into human-readable form while preserving exact server value.
 * Never performs simulation math — strictly formats a number returned by FastAPI.
 */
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
    eyebrow: 'FUTURE RURAL OBSERVATORY · NIGHT SIMULATION',
    langToggleLabel: '한국어',
    runGeminiBtn: 'Run Village AI',
    replaySavedBtn: 'Replay Saved Run',
    runningStatus: 'Coordinating Village AI…',
    playBtn: 'Play',
    pauseBtn: 'Pause',
    restartBtn: 'Restart',
    whyPredictionBtn: 'Why this prediction?',
    closeDialogBtn: 'Close',
    camOverview: 'Town Overview',
    camResident: 'Resident Home (Model)',
    camHospital: 'Goheung General Hospital',
    camFollow: 'Follow Active Unit',
    commonClockTitle: 'Common Simulation Clock (Parallel Tracks)',
    commonClockHint: 'Multiple actions run simultaneously. Total time is start-to-finish elapsed clock time; total cost is the sum of step costs.',
    incidentHeader: '02:14 AM · Nocturnal Health Alert (Non-Diagnostic)',
    noDiagnosisNotice: 'No medical diagnosis is made. This simulation shows only the process of receiving timely assistance.',
    stepsHeader: 'Village AI Action Log',
    productsHeader: '2035 Ideal Product Catalog & Basis',
    osmVerifyHeader: 'Goheung-eup OpenStreetMap Verification',
    summaryCompletedBadge: 'Resident Reached 24h Emergency Care',
    summaryInProgressBadge: 'Assistance in Progress',
    totalElapsedLabel: 'Total Elapsed Time (Common Clock)',
    totalCostLabel: 'Total Assistance Cost (Sum)',
    monthlyLivingLabel: 'Est. Monthly Living Cost (2035 Ideal)',
    sourceLiveGemini: 'Live Gemini Function Loop',
    sourceSavedReplay: 'Verified Saved Replay',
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
    rejectedHeader: 'Server-Rejected AI Attempts',
    qaBadgePassed: 'Server QA Verified',
    qaBadgeFailed: 'Server QA Violation',
  },
  ko: {
    eyebrow: '미래의 지방 시뮬레이터 · 심야 상황 관측',
    langToggleLabel: 'English',
    runGeminiBtn: '마을 AI 실행',
    replaySavedBtn: '저장된 결과 재생',
    runningStatus: '마을 AI 판단 중…',
    playBtn: '재생',
    pauseBtn: '일시정지',
    restartBtn: '처음부터',
    whyPredictionBtn: '예측 이유 보기',
    closeDialogBtn: '닫기',
    camOverview: '고흥읍 전체 보기',
    camResident: '독거 주민의 집 (모형)',
    camHospital: '고흥종합병원 (응급실)',
    camFollow: '이동 중인 기기 추적',
    commonClockTitle: '공통 시뮬레이션 시계 (동시 진행 트랙)',
    commonClockHint: '여러 행동이 동시에 진행됩니다. 총 시간은 시작부터 끝까지 흐른 시간이고, 총 비용은 각 행동 비용의 합입니다.',
    incidentHeader: '새벽 02:14 · 몸 상태 이상 알림 (병명 진단 없음)',
    noDiagnosisNotice: '병을 진단하는 말은 하지 않으며, 도움을 받는 과정만 보여 줍니다.',
    stepsHeader: '마을 AI 행동 기록',
    productsHeader: '2035년 이상 버전 제품 목록 및 근거 구분',
    osmVerifyHeader: '고흥읍 OpenStreetMap 실제 자료 확인표',
    summaryCompletedBadge: '주민 도움 완료 (고흥종합병원 응급실 도착)',
    summaryInProgressBadge: '도움 진행 중',
    totalElapsedLabel: '전체 걸린 시간 (공통 시계 경과)',
    totalCostLabel: '전체 비용 (각 비용의 합)',
    monthlyLivingLabel: '이곳에서 한 달 사는 데 드는 돈 (2035 이상)',
    sourceLiveGemini: '실시간 Gemini 함수 호출',
    sourceSavedReplay: '저장된 검증 결과 재생',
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
    rejectedHeader: '코드가 거부한 행동 기록',
    qaBadgePassed: '서버 자동 검증 통과',
    qaBadgeFailed: '서버 검증 실패',
  },
} as const;
