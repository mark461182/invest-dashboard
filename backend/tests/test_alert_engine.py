"""알림 룰 평가 — 순수 함수 check_rule + rule_text."""

from app.services.alerts.engine import VALID_RULES, check_rule, rule_text


def test_price_above():
    assert check_rule("price_above", 300000, 300000, None)  # 경계 포함
    assert check_rule("price_above", 300000, 310000, None)
    assert not check_rule("price_above", 300000, 299999, None)


def test_price_below():
    assert check_rule("price_below", 250000, 250000, None)
    assert check_rule("price_below", 250000, 240000, None)
    assert not check_rule("price_below", 250000, 250001, None)


def test_change_pct_rules():
    assert check_rule("change_pct_above", 5.0, None, 5.0)
    assert check_rule("change_pct_above", 5.0, None, 7.2)
    assert not check_rule("change_pct_above", 5.0, None, 4.9)
    assert check_rule("change_pct_below", -3.0, None, -3.5)
    assert not check_rule("change_pct_below", -3.0, None, -1.0)


def test_none_values_never_fire():
    assert not check_rule("price_above", 300000, None, None)
    assert not check_rule("price_above", None, 310000, None)
    assert not check_rule("change_pct_above", 5.0, 310000, None)


def test_non_price_rules_return_false_in_tick_path():
    # drawdown/공시 룰은 틱 경로가 아닌 주기 점검에서 평가
    assert not check_rule("drawdown_below", -15, 100, -20)
    assert not check_rule("bad_disclosure", None, 100, 0)


def test_rule_text_korean():
    assert "이상" in rule_text("price_above", 300000)
    assert "300,000" in rule_text("price_above", 300000)
    assert "낙폭" in rule_text("drawdown_below", -15)
    assert set(VALID_RULES) == {
        "price_above", "price_below", "change_pct_above", "change_pct_below",
        "drawdown_below", "bad_disclosure",
    }
