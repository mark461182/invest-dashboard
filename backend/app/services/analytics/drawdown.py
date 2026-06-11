"""전고점 대비 낙폭(drawdown) 계산 — 순수 로직 (표준 라이브러리만 사용).

docs/CONTRACT.md §3:
    compute_drawdown(rows, threshold=-0.10) -> dict
    rows = [("YYYY-MM-DD", close), ...] 날짜 오름차순.
    반환 = CONTRACT §1 drawdown 응답에서 "code"를 뺀 dict.
"""

import logging
import math
from datetime import date

logger = logging.getLogger(__name__)

# 부동소수점 안전 마진 (예: 90/100-1 == -0.09999999999999998 도 -10% 이벤트로 취급)
_EPS = 1e-9


def _days_between(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def compute_drawdown(
    rows: list[tuple[str, float]], threshold: float = -0.10
) -> dict:
    """일봉 종가 시계열로 drawdown 시리즈와 -threshold 이상 낙폭 이벤트를 계산한다.

    - series: 각 시점 dd_pct = (close / 지금까지의 최고 close - 1) * 100 (소수 2자리).
    - events: 피크 갱신 시점부터 이전 피크 회복(close >= peak) 직전까지의 excursion 중
      낙폭이 threshold 이하로 내려간 적이 있는 경우 1건. peak_date 오름차순.
    - close <= 0 (또는 비유한값) 행은 무시한다.
    """
    # 유효 행만 필터 (close <= 0, NaN/inf, 파싱 불가 무시)
    valid: list[tuple[str, float]] = []
    for d, c in rows:
        try:
            close = float(c)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(close) or close <= 0:
            continue
        valid.append((d, close))

    if not valid:
        return {"current_dd_pct": None, "series": [], "events": []}

    series: list[dict] = []
    events: list[dict] = []

    # 현재 excursion 상태
    peak_date, peak = valid[0]
    trough_date, trough = valid[0]

    def _close_excursion(recovery_date: str | None) -> None:
        """현재 excursion 종료. 깊이가 threshold 이하였으면 이벤트로 기록."""
        depth_ratio = trough / peak - 1.0
        if depth_ratio <= threshold + _EPS:
            events.append(
                {
                    "peak_date": peak_date,
                    "trough_date": trough_date,
                    "depth_pct": round(depth_ratio * 100, 2),
                    "days_to_trough": _days_between(peak_date, trough_date),
                    "recovery_date": recovery_date,
                    "recovery_days": (
                        _days_between(peak_date, recovery_date)
                        if recovery_date is not None
                        else None
                    ),
                }
            )

    for i, (d, close) in enumerate(valid):
        if i > 0:
            if close >= peak:
                # 이전 피크 회복(동일가 포함) 또는 신고점 → excursion 종료, 새 excursion 시작
                _close_excursion(recovery_date=d)
                peak_date, peak = d, close
                trough_date, trough = d, close
            elif close < trough:
                # 최저점 갱신 (동일 최저는 첫 번째 유지)
                trough_date, trough = d, close
        dd_pct = round((close / peak - 1.0) * 100, 2)
        series.append({"time": d, "close": close, "dd_pct": dd_pct})

    # 마지막까지 미회복인 excursion
    _close_excursion(recovery_date=None)

    return {
        "current_dd_pct": series[-1]["dd_pct"],
        "series": series,
        "events": events,
    }
