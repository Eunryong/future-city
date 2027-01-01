import type { components } from '../types';

export type Locale = 'en' | 'ko';
export type LocalizedText = components['schemas']['LocalizedText'];
export type EpistemicBasis = components['schemas']['ProductAvailability']['yearBasis'];
export type MomentId = components['schemas']['DayMomentConfig']['momentId'];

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

export const MOMENT_SHORT_LABELS: Record<MomentId, { en: string; ko: string }> = {
  morning: { en: '1. Morning', ko: '1. 아침' },
  afternoon: { en: '2. Afternoon', ko: '2. 낮' },
  evening: { en: '3. Evening', ko: '3. 저녁' },
  night: { en: '4. Night', ko: '4. 밤' },
};

export const MOMENT_SPOT_CAM_LABELS: Record<MomentId, { en: string; ko: string }> = {
  morning: { en: 'Beside the Field', ko: '밭 보기' },
  afternoon: { en: 'Traditional Market', ko: '고흥전통시장 보기' },
  evening: { en: 'Neighbor Lane', ko: '골목과 이웃 보기' },
  night: { en: 'General Hospital', ko: '고흥종합병원 보기' },
};

export const UI_STRINGS = {
  en: {
    eyebrow: 'GOHEUNG · 2035 · LIVING A DAY IN THE FUTURE COUNTRYSIDE',
    arrivalHeadlineByMoment: {
      morning: 'Your first morning in Goheung, 2035 — after leaving the city.',
      afternoon: 'Your first afternoon in Goheung, 2035 — getting around & market errands.',
      evening: 'Your first evening in Goheung, 2035 — warm sunset along our village lane.',
      night: 'Your first night in Goheung, 2035 — safe support even when living alone.',
    },
    arrivalBodyByMoment: {
      morning:
        'You live in a small house beside a quiet lane and field in Goheung-eup. Choose how to start your morning or ask the village AI a question.',
      afternoon:
        'Midday sun shines over Goheung-eup. Visit Goheung Traditional Market by autonomous shuttle or receive small daily essentials by drone.',
      evening:
        'Golden sunset settles over our village lane. Let the helper robot tidy your porch while you step next door to greet your neighbor.',
      night:
        'Late at night, your watch notices a sudden body-state shift and connects 119, hospital staff, and village assistance without diagnosing illness.',
    },
    langToggleLabel: '한국어',
    whyPredictionBtn: 'Why this prediction?',
    closeDialogBtn: 'Close',
    camFollow: 'Follow Me',
    camHome: 'Front of My Home',
    camField: 'Beside the Field',
    camMap: 'Open Town Map',
    playBtn: 'Play',
    pauseBtn: 'Pause',
    restartBtn: 'From Start',
    tabMyDay: 'My Day',
    tabTechCost: 'Village Tech & Costs',
    tabAiSources: 'AI Judgment & Sources',
    chooseActionByMoment: {
      morning: 'What will you do this morning?',
      afternoon: 'How will you run your afternoon errand?',
      evening: 'How will you spend your evening?',
      night: 'Night Assistance Condition',
    },
    otherConditionsToggleShow: 'View Other Conditions (B · C)',
    otherConditionsToggleHide: 'Hide Other Conditions (B · C)',
    askQuestionLabel: 'Or ask the village AI directly',
    askSubmitBtn: 'Ask & Watch',
    rerunGeminiBtn: 'Run Village AI Live',
    runningStatus: 'Village AI preparing…',
    happeningNowHeader: 'What I Am Experiencing So Far',
    unfoldingByMoment: {
      morning: 'Live through the morning to see how much time and money it takes.',
      afternoon: 'Watch your afternoon trip unfold to see the time and money spent.',
      evening: 'Spend the evening in the lane to see how your chores and visit play out.',
      night: 'Follow the night assistance process through safe hospital handover.',
    },
    momentFinishedHeader: 'Moment Summary',
    totalElapsedLabel: 'Time in This Moment',
    totalCostLabel: 'Cost in This Moment',
    cumulativeElapsedLabel: 'Cumulative Time Today',
    cumulativeCostLabel: 'Cumulative Cost Today',
    nextMomentBtn: {
      morning: 'Continue to Afternoon →',
      afternoon: 'Continue to Evening →',
      evening: 'Continue to Night →',
    },
    dayCompleteHeader: 'End of My First Day in 2035 Goheung',
    fullDayTimeLabel: 'Total Time Assisted Today (All 4 Moments)',
    fullDayCostLabel: 'Total Money Spent Today (All 4 Moments)',
    monthlyLivingLabel: 'Living Here for a Month (2035 Ideal)',
    alreadyStartedHeader: 'Already Started in Goheung (2027 Facts)',
    worldFacilitiesHeader: 'Places in My 2035 Village',
    productsHeader: 'Technologies in the Village & Costs',
    aiLogHeader: 'Chronological Village AI Decisions',
    scheduleHeader: 'Common Simulation Clock Schedule',
    osmVerifyHeader: 'Goheung-eup OpenStreetMap Facility Check',
    tokensUsedLabel: 'Gemini Tokens Used',
    sourceLiveGemini: 'Live Gemini Run',
    sourceSavedGemini: 'Saved Gemini Run',
    sourceFixture: 'Test Fixture',
    badgeRejected: 'Rejected by Server',
    badgeRedecided: 'Re-decided after rejection',
    badgeEstimate: 'Estimated (Dry Run)',
    canDoLabel: 'Can do',
    cannotDoLabel: 'Cannot do',
    speedLabel: 'Speed',
    costLabel: '2035 Cost',
    yearAvailLabel: '2027 Baseline',
    regionalAvailLabel: 'In Goheung',
    sourcesLabel: 'Source',
    noSourceAssumption: 'Assumption (no external source)',
    houseLegendBadge: 'Village Houses (~320): Model · Farmland & Roads: OpenStreetMap',
    securityClearedNote: 'Security zones left blank · Coordinates & contour lines hidden',
    footerRoadsLabel: 'Roads, Farmland & Key Facilities:',
    footerTerrainLabel: 'Terrain (90m):',
    qaBadgePassed: 'All Automated Checks Passed',
    qaBadgeFailed: 'Automated Check Failed',
    noDiagnosisNotice: 'No illness diagnosis is made; shows only safe assistance.',
  },
  ko: {
    eyebrow: '고흥 · 2035년 · 미래의 지방에서 하루 살아 보기',
    arrivalHeadlineByMoment: {
      morning: '도시를 떠나 2035년 고흥에 온 첫날 아침입니다.',
      afternoon: '도시를 떠나 2035년 고흥에 온 첫날 낮입니다.',
      evening: '도시를 떠나 2035년 고흥에 온 첫날 저녁입니다.',
      night: '도시를 떠나 2035년 고흥에 온 첫날 밤입니다.',
    },
    arrivalBodyByMoment: {
      morning:
        '고흥읍 조용한 골목과 밭 옆의 작은 집에서 하루가 시작됩니다. 오늘 아침 할 일을 고르거나 마을 AI에게 직접 물어보세요.',
      afternoon:
        '맑은 한낮의 고흥읍에서 무인차를 불러 고흥전통시장에 장을 보러 가거나, 작은 생필품을 드론으로 받아 보세요.',
      evening:
        '따뜻한 저녁노을이 내려앉은 마을 골목에서 가정용 로봇에게 마당 정리를 맡기고 옆집 이웃과 인사를 나눕니다.',
      night:
        '혼자 지내는 깊은 밤 갑자기 몸 상태 변화가 생겨도, 병을 진단하지 않고 119·당직 의료진 연결과 이동을 안전하게 돕습니다.',
    },
    langToggleLabel: 'English',
    whyPredictionBtn: '예측 이유 보기',
    closeDialogBtn: '닫기',
    camFollow: '나를 따라가기',
    camHome: '내 집 앞',
    camField: '밭 보기',
    camMap: '전체 지도 열기',
    playBtn: '재생',
    pauseBtn: '일시정지',
    restartBtn: '처음부터',
    tabMyDay: '나의 하루',
    tabTechCost: '우리 마을의 기술과 비용',
    tabAiSources: 'AI 판단 과정과 자료 근거',
    chooseActionByMoment: {
      morning: '오늘 아침 무엇을 할까요?',
      afternoon: '낮 이동과 장보기를 어떻게 할까요?',
      evening: '저녁 집안일과 이웃 인사를 어떻게 할까요?',
      night: '밤에 갑자기 아플 때의 상황',
    },
    otherConditionsToggleShow: '다른 상황 보기 (상황 B · C)',
    otherConditionsToggleHide: '다른 상황 접기 (상황 B · C)',
    askQuestionLabel: '또는 마을 AI에게 직접 질문하기',
    askSubmitBtn: '질문하기',
    rerunGeminiBtn: '마을 AI 새로 실행',
    runningStatus: '마을 AI가 준비 중…',
    happeningNowHeader: '지금 내가 겪고 있는 순간',
    unfoldingByMoment: {
      morning: '아침 일과가 끝까지 진행되면 걸린 시간과 든 돈이 정리됩니다.',
      afternoon: '낮 장보기와 배달이 끝나면 이번 순간에 쓴 시간과 돈이 정리됩니다.',
      evening: '저녁 마당 정리와 이웃 인사가 끝나면 쓴 시간과 돈이 정리됩니다.',
      night: '응급실 인계까지 도움을 받는 과정이 끝나면 하루 전체 합계가 나옵니다.',
    },
    momentFinishedHeader: '이번 순간을 마치고 난 기록',
    totalElapsedLabel: '이번 순간에 걸린 시간',
    totalCostLabel: '이번 순간에 든 돈',
    cumulativeElapsedLabel: '오늘 지금까지 누적 시간',
    cumulativeCostLabel: '오늘 지금까지 누적 비용',
    nextMomentBtn: {
      morning: '다음 순간으로 · 낮(이동과 장보기) →',
      afternoon: '다음 순간으로 · 저녁(집안일과 이웃) →',
      evening: '다음 순간으로 · 밤 →',
    },
    dayCompleteHeader: '2035년 고흥에서 살아 본 하루 합계',
    fullDayTimeLabel: '오늘 하루 쓴 전체 시간 (네 순간 합계)',
    fullDayCostLabel: '오늘 하루 쓴 전체 비용 (네 순간 합계)',
    monthlyLivingLabel: '이곳에서 한 달 사는 데 드는 돈 (2035 이상)',
    alreadyStartedHeader: '고흥에서 이미 시작된 것 (2027년 사실)',
    worldFacilitiesHeader: '2035년 우리 마을의 장소들',
    productsHeader: '우리 마을에 들어온 기술과 비용',
    aiLogHeader: '마을 AI 시간순 판단·거부·재판단 기록',
    scheduleHeader: '공통 시계 시간표',
    osmVerifyHeader: '고흥읍 OpenStreetMap 자료 확인표',
    tokensUsedLabel: '사용 토큰',
    sourceLiveGemini: '실시간 Gemini 실행',
    sourceSavedGemini: '저장된 실제 Gemini 결과',
    sourceFixture: '테스트 픽스처',
    badgeRejected: '서버 거부',
    badgeRedecided: '거부 후 재판단',
    badgeEstimate: '예상 시간·비용 조회',
    canDoLabel: '할 수 있는 일',
    cannotDoLabel: '못 하는 일',
    speedLabel: '속도',
    costLabel: '2035년 비용',
    yearAvailLabel: '출발 근거',
    regionalAvailLabel: '고흥 적용',
    sourcesLabel: '출처',
    noSourceAssumption: '가정 (별도 출처 없음)',
    houseLegendBadge: '일반 주택(약 320채): 모형 · 농지·길·주요시설: OpenStreetMap',
    securityClearedNote: '보안시설 구역 비움 · 좌표 및 등고선 미표시',
    footerRoadsLabel: '길·농지·주요시설 출처:',
    footerTerrainLabel: '지형(90m) 출처:',
    qaBadgePassed: '자동 검증 통과',
    qaBadgeFailed: '자동 검증 실패',
    noDiagnosisNotice: '병을 진단하는 말은 하지 않으며, 도움을 받는 과정만 보여 줍니다.',
  },
} as const;
