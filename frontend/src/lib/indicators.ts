/** 경제지표 한국어 가이드 — 캘린더에서 지표 클릭 시 표시. 없는 지표는 멘토에게 위임. */

export interface IndicatorGuide {
  name: string;
  what: string; // 무엇을 측정하나
  why: string; // 왜 시장이 보나
  reading: string; // 높으면/낮으면 어떻게 읽나
}

const GUIDES: { keywords: string[]; guide: IndicatorGuide }[] = [
  {
    keywords: ["cpi", "consumer price"],
    guide: {
      name: "CPI (소비자물가지수)",
      what: "소비자가 사는 물건·서비스 가격이 1년 전보다 얼마나 올랐는지(인플레이션).",
      why: "연준(Fed) 금리 결정의 핵심 근거. 물가가 높으면 금리를 올리거나 늦게 내린다.",
      reading: "예상보다 높음 = 금리 인하 지연 우려 → 주식에 보통 악재. 예상보다 낮음 = 호재.",
    },
  },
  {
    keywords: ["ppi", "producer price"],
    guide: {
      name: "PPI (생산자물가지수)",
      what: "기업이 생산 단계에서 겪는 가격 변화. CPI보다 한발 앞선 물가 신호.",
      why: "생산자 가격이 오르면 시차를 두고 소비자물가(CPI)로 전가되는 경향.",
      reading: "예상 상회 = 인플레 압력 지속 신호 → 악재로 읽히는 경우가 많다.",
    },
  },
  {
    keywords: ["pce"],
    guide: {
      name: "PCE (개인소비지출 물가)",
      what: "연준이 공식적으로 가장 중시하는 물가 지표 (CPI보다 포괄 범위가 넓음).",
      why: "연준의 물가 목표 2%가 바로 이 지표 기준이다.",
      reading: "근원(Core) PCE가 2%에 가까워질수록 금리 인하 기대 ↑.",
    },
  },
  {
    keywords: ["fomc", "fed interest", "federal funds", "rate decision", "fed rate"],
    guide: {
      name: "FOMC (연준 금리 결정)",
      what: "미국 중앙은행이 기준금리를 정하는 회의. 연 8회.",
      why: "금리는 모든 자산 가격의 기준점. 결정문 문구와 의장 기자회견까지 시장이 분석한다.",
      reading: "인하/완화적 발언 = 보통 호재. 동결이어도 '매파적(긴축적)' 발언이면 악재.",
    },
  },
  {
    keywords: ["nonfarm", "payrolls", "고용보고서"],
    guide: {
      name: "비농업 고용 (Nonfarm Payrolls)",
      what: "미국에서 한 달간 늘어난 일자리 수. 매월 첫째 금요일 발표.",
      why: "고용이 너무 뜨거우면 임금↑→물가↑→금리 인하 지연. 너무 식으면 침체 우려.",
      reading: "해석이 양면적: 적당히 둔화 = 호재, 급격히 둔화 = 침체 공포로 악재.",
    },
  },
  {
    keywords: ["jobless claims", "unemployment claims", "실업수당"],
    guide: {
      name: "신규 실업수당 청구",
      what: "지난주 처음 실업수당을 신청한 사람 수. 매주 목요일 발표되는 고빈도 고용 지표.",
      why: "노동시장 균열을 가장 빨리 보여주는 주간 지표.",
      reading: "예상보다 많음 = 고용 둔화 → 침체 우려면 악재, 금리 인하 기대면 호재 (맥락 의존).",
    },
  },
  {
    keywords: ["unemployment rate", "실업률"],
    guide: {
      name: "실업률",
      what: "일할 의사가 있는 사람 중 일자리가 없는 비율.",
      why: "연준의 양대 책무(물가·고용) 중 고용 측 핵심 지표.",
      reading: "갑작스러운 상승은 침체 신호로 읽혀 주식에 악재.",
    },
  },
  {
    keywords: ["gdp"],
    guide: {
      name: "GDP (국내총생산)",
      what: "한 분기 동안 경제가 만들어낸 모든 것의 합. 경제 성장률 그 자체.",
      why: "성장 둔화/침체 여부를 공식 확인하는 지표.",
      reading: "예상 상회 = 경기 탄탄 → 보통 호재. 단, 너무 뜨거우면 금리 우려로 반대로 가기도.",
    },
  },
  {
    keywords: ["retail sales", "소매판매"],
    guide: {
      name: "소매판매",
      what: "소비자들이 실제로 지갑을 연 금액. 미국 경제의 70%가 소비다.",
      why: "소비가 꺾이면 기업 실적도 꺾인다 — 경기 방향의 선행 신호.",
      reading: "예상 상회 = 소비 견조 → 호재 (단 인플레 국면에선 금리 우려로 중화되기도).",
    },
  },
  {
    keywords: ["ism", "pmi", "purchasing managers"],
    guide: {
      name: "PMI (구매관리자지수)",
      what: "기업 구매 담당자들에게 '경기 좋아지고 있나요?'를 설문한 지수.",
      why: "실제 생산 데이터보다 1~2달 빠른 선행 지표.",
      reading: "50 이상 = 확장, 50 미만 = 위축. 50 경계를 넘나들 때 시장이 민감하게 반응.",
    },
  },
  {
    keywords: ["consumer confidence", "michigan", "소비자심리"],
    guide: {
      name: "소비자심리지수",
      what: "소비자들이 경제를 얼마나 낙관/비관하는지 설문 조사.",
      why: "심리가 식으면 소비가 식는다 — 소매판매의 선행 신호.",
      reading: "급락 시 소비 둔화 우려. 미시간 지수는 기대 인플레이션 항목도 같이 봐야 한다.",
    },
  },
  {
    keywords: ["housing", "home sales", "building permits", "주택"],
    guide: {
      name: "주택 지표",
      what: "주택 착공·허가·판매 — 금리에 가장 민감한 실물 부문.",
      why: "금리 인상/인하 효과가 실물 경제에 전달되는지 보는 창구.",
      reading: "금리 인하 국면에서 주택 지표 반등 = 경기 연착륙 신호로 호재.",
    },
  },
];

export function findIndicatorGuide(event: string): IndicatorGuide | null {
  const lower = event.toLowerCase();
  for (const { keywords, guide } of GUIDES) {
    if (keywords.some((k) => lower.includes(k))) return guide;
  }
  return null;
}
