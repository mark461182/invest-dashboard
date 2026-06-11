"""OpenDART 공시 수집 + 악재 키워드 태깅."""

import json
import logging
from datetime import date, timedelta

from ...config import settings
from ...database import SessionLocal
from ...models import Disclosure

logger = logging.getLogger(__name__)

#: CONTRACT §3 악재 키워드
BAD_KEYWORDS: list[str] = [
    "유상증자",
    "무상감자",
    "감자",
    "전환사채",
    "신주인수권",
    "교환사채",
    "소송",
    "영업정지",
    "거래정지",
    "불성실공시",
    "회생",
    "파산",
    "관리종목",
    "상장폐지",
    "감사의견",
    "의견거절",
    "횡령",
    "배임",
]

_dart = None  # OpenDartReader lazy 싱글톤


def _get_dart():
    """OpenDartReader 인스턴스 (키 없거나 초기화 실패 시 None)."""
    global _dart
    if _dart is None and settings.has_dart:
        try:
            import OpenDartReader

            _dart = OpenDartReader(settings.dart_api_key)
        except Exception:
            logger.exception("OpenDartReader 초기화 실패")
            _dart = None
    return _dart


def _tag(title: str) -> tuple[bool, list[str]]:
    """제목에 포함된 악재 키워드 → (is_bad, tags)."""
    tags = [kw for kw in BAD_KEYWORDS if kw in (title or "")]
    return (len(tags) > 0, tags)


def _upsert_rows(rows: list[dict]) -> int:
    """DART list DataFrame 레코드들을 disclosures에 merge upsert."""
    count = 0
    with SessionLocal() as db:
        for row in rows:
            stock_code = str(row.get("stock_code") or "").strip()
            if not stock_code:
                continue  # 비상장사 제외
            rcept_no = str(row.get("rcept_no") or "").strip()
            if not rcept_no:
                continue
            title = str(row.get("report_nm") or "").strip()
            rcept_dt = str(row.get("rcept_dt") or "").strip()
            if len(rcept_dt) == 8 and rcept_dt.isdigit():
                rcept_dt = f"{rcept_dt[:4]}-{rcept_dt[4:6]}-{rcept_dt[6:]}"
            is_bad, tags = _tag(title)
            db.merge(
                Disclosure(
                    rcept_no=rcept_no,
                    code=stock_code,
                    corp_name=str(row.get("corp_name") or "").strip(),
                    title=title,
                    rcept_dt=rcept_dt,
                    url=f"https://dart.fss.or.kr/dsaf001/main.do?rcpNo={rcept_no}",
                    is_bad=is_bad,
                    tags=json.dumps(tags, ensure_ascii=False),
                )
            )
            count += 1
        db.commit()
    return count


def collect_disclosures(days: int = 3) -> int:
    """전 시장 최근 공시 수집. DART 키 없으면 0."""
    if not settings.has_dart:
        return 0
    dart = _get_dart()
    if dart is None:
        return 0
    end = date.today()
    start = end - timedelta(days=days)
    try:
        df = dart.list(start=start.isoformat(), end=end.isoformat())
    except Exception:
        logger.warning("DART 전시장 공시 조회 실패", exc_info=True)
        return 0
    if df is None or len(df) == 0:
        return 0
    try:
        count = _upsert_rows(df.to_dict("records"))
    except Exception:
        logger.exception("공시 upsert 실패")
        return 0
    logger.info("collect_disclosures 완료: %d건 (최근 %d일)", count, days)
    return count


def collect_stock_disclosures(code: str, days: int = 365) -> int:
    """종목 단위 공시 수집 (stocks 라우터 on-demand용)."""
    if not settings.has_dart:
        return 0
    dart = _get_dart()
    if dart is None:
        return 0
    end = date.today()
    start = end - timedelta(days=days)
    try:
        df = dart.list(code, start=start.isoformat(), end=end.isoformat())
    except Exception:
        logger.warning("DART 종목 공시 조회 실패: %s", code, exc_info=True)
        return 0
    if df is None or len(df) == 0:
        return 0
    try:
        count = _upsert_rows(df.to_dict("records"))
    except Exception:
        logger.exception("종목 공시 upsert 실패: %s", code)
        return 0
    logger.info("collect_stock_disclosures 완료: %s %d건", code, count)
    return count
