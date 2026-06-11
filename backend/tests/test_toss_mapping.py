"""토스 공식 OpenAPI 스펙(HoldingsOverview/HoldingsItem) 응답 매핑 테스트.

스펙 출처: https://openapi.tossinvest.com/openapi-docs/latest/openapi.json (2026-06)
숫자는 전부 decimal 문자열, 손익률은 소수비율(0.1077 = 10.77%).
"""

import pytest

from app.services.toss.client import TossError, _map_balance_body


def _spec_body(items: list[dict]) -> dict:
    return {
        "result": {
            "totalPurchaseAmount": {},
            "marketValue": {},
            "profitLoss": {},
            "dailyProfitLoss": {},
            "items": items,
        }
    }


KR_ITEM = {
    "symbol": "005930",
    "name": "삼성전자",
    "marketCountry": "KR",
    "currency": "KRW",
    "quantity": "10",
    "lastPrice": "299000",
    "averagePurchasePrice": "250000",
    "marketValue": {"purchaseAmount": "2500000", "amount": "2990000", "amountAfterCost": "2950000"},
    "profitLoss": {"amount": "490000", "amountAfterCost": "450000", "rate": "0.196", "rateAfterCost": "0.18"},
    "dailyProfitLoss": {"amount": "-35000", "rate": "-0.0116"},
    "cost": {"commission": "440", "tax": "5380"},
}

US_ITEM = {
    "symbol": "AAPL",
    "name": "Apple",
    "marketCountry": "US",
    "currency": "USD",
    "quantity": "3.5",
    "lastPrice": "291.58",
    "averagePurchasePrice": "200.00",
    "marketValue": {"purchaseAmount": "700.00", "amount": "1020.53", "amountAfterCost": "1015.00"},
    "profitLoss": {"amount": "320.53", "amountAfterCost": "315.00", "rate": "0.4579", "rateAfterCost": "0.45"},
    "dailyProfitLoss": {"amount": "3.10", "rate": "0.003"},
    "cost": {"commission": "1.02", "tax": None},
}


def test_spec_kr_item_mapping():
    result = _map_balance_body(_spec_body([KR_ITEM]))
    [h] = result["holdings"]
    assert h["code"] == "005930"
    assert h["name"] == "삼성전자"
    assert h["market"] == "KR"
    assert h["currency"] == "KRW"
    assert h["qty"] == 10.0
    assert h["avg_price"] == 250000.0
    assert h["current_price"] == 299000.0
    assert h["value"] == 2990000.0  # marketValue.amount 우선
    assert h["pnl"] == 490000.0
    assert h["pnl_pct"] == pytest.approx(19.6)  # rate 0.196 → 19.6%


def test_spec_us_item_mapping():
    result = _map_balance_body(_spec_body([US_ITEM]))
    [h] = result["holdings"]
    assert h["market"] == "US"
    assert h["currency"] == "USD"
    assert h["qty"] == 3.5
    assert h["pnl_pct"] == pytest.approx(45.79)


def test_spec_empty_items_is_valid():
    """보유 0건은 정상 (빈 계좌) — 에러가 아니라 빈 holdings."""
    result = _map_balance_body(_spec_body([]))
    assert result["holdings"] == []


def test_spec_missing_market_value_falls_back_to_qty_times_price():
    item = {k: v for k, v in KR_ITEM.items() if k != "marketValue"}
    result = _map_balance_body(_spec_body([item]))
    [h] = result["holdings"]
    assert h["value"] == pytest.approx(10 * 299000.0)


def test_unknown_enum_values_degrade_gracefully():
    """스펙 명시: 클라이언트는 unknown enum 허용해야 함 — 코드 형태로 추론."""
    item = dict(KR_ITEM, marketCountry="JP", currency="JPY")
    result = _map_balance_body(_spec_body([item]))
    [h] = result["holdings"]
    assert h["market"] == "KR"  # 6자리 숫자 코드 → KR 추론
    assert h["currency"] == "KRW"


def test_non_spec_body_raises_clear_error():
    with pytest.raises(TossError):
        _map_balance_body({"unexpected": True})
