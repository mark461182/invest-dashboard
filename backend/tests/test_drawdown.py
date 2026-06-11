"""compute_drawdown 핵심 로직 테스트 (CONTRACT §3 / §1 drawdown)."""

from datetime import date

from app.services.analytics.drawdown import compute_drawdown


def days(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def test_monotonic_rise_no_events():
    rows = [
        ("2024-01-01", 100.0),
        ("2024-01-02", 101.0),
        ("2024-01-03", 105.0),
        ("2024-01-04", 110.0),
    ]
    result = compute_drawdown(rows)
    assert result["events"] == []
    assert result["current_dd_pct"] == 0.0
    assert [p["dd_pct"] for p in result["series"]] == [0.0, 0.0, 0.0, 0.0]
    assert [p["time"] for p in result["series"]] == [d for d, _ in rows]


def test_simple_v_shape():
    rows = [
        ("2024-01-01", 100.0),
        ("2024-02-01", 80.0),
        ("2024-03-01", 110.0),
    ]
    result = compute_drawdown(rows)
    assert result["current_dd_pct"] == 0.0
    assert [p["dd_pct"] for p in result["series"]] == [0.0, -20.0, 0.0]

    assert len(result["events"]) == 1
    ev = result["events"][0]
    assert ev["peak_date"] == "2024-01-01"
    assert ev["trough_date"] == "2024-02-01"
    assert ev["depth_pct"] == -20.0
    assert ev["recovery_date"] == "2024-03-01"
    assert ev["days_to_trough"] == days("2024-01-01", "2024-02-01") == 31
    assert ev["recovery_days"] == days("2024-01-01", "2024-03-01") == 60


def test_unrecovered_ongoing_drawdown():
    rows = [
        ("2024-01-01", 100.0),
        ("2024-01-10", 95.0),
        ("2024-01-20", 85.0),
    ]
    result = compute_drawdown(rows)
    assert result["current_dd_pct"] == -15.0
    assert result["current_dd_pct"] == result["series"][-1]["dd_pct"]

    assert len(result["events"]) == 1
    ev = result["events"][0]
    assert ev["peak_date"] == "2024-01-01"
    assert ev["trough_date"] == "2024-01-20"
    assert ev["depth_pct"] == -15.0
    assert ev["recovery_date"] is None
    assert ev["recovery_days"] is None
    assert ev["days_to_trough"] == days("2024-01-01", "2024-01-20") == 19


def test_shallow_correction_not_an_event():
    rows = [
        ("2024-01-01", 100.0),
        ("2024-01-15", 91.0),  # -9% — threshold(-10%) 미달
        ("2024-02-01", 101.0),
    ]
    result = compute_drawdown(rows)
    assert result["events"] == []
    assert result["series"][1]["dd_pct"] == -9.0
    assert result["current_dd_pct"] == 0.0


def test_two_consecutive_events_sorted_by_peak_date():
    rows = [
        ("2024-01-01", 100.0),
        ("2024-01-15", 80.0),
        ("2024-02-01", 105.0),
        ("2024-02-20", 90.0),
        ("2024-03-10", 106.0),
    ]
    result = compute_drawdown(rows)
    assert len(result["events"]) == 2
    ev1, ev2 = result["events"]
    assert ev1["peak_date"] == "2024-01-01"
    assert ev1["trough_date"] == "2024-01-15"
    assert ev1["depth_pct"] == -20.0
    assert ev1["recovery_date"] == "2024-02-01"
    assert ev2["peak_date"] == "2024-02-01"
    assert ev2["trough_date"] == "2024-02-20"
    assert ev2["depth_pct"] == round((90 / 105 - 1) * 100, 2) == -14.29
    assert ev2["recovery_date"] == "2024-03-10"
    # peak_date 오름차순
    assert ev1["peak_date"] < ev2["peak_date"]


def test_recovery_on_exact_peak_close():
    """close == peak(정확히 같음)도 회복으로 인정."""
    rows = [
        ("2024-01-01", 100.0),
        ("2024-01-10", 85.0),
        ("2024-01-31", 100.0),
    ]
    result = compute_drawdown(rows)
    assert len(result["events"]) == 1
    ev = result["events"][0]
    assert ev["depth_pct"] == -15.0
    assert ev["recovery_date"] == "2024-01-31"
    assert ev["recovery_days"] == days("2024-01-01", "2024-01-31") == 30
    assert result["current_dd_pct"] == 0.0


def test_custom_threshold():
    rows = [
        ("2024-01-01", 100.0),
        ("2024-01-08", 93.0),  # -7%
        ("2024-01-20", 101.0),
    ]
    # 기본 -10% 기준으로는 이벤트 아님
    assert compute_drawdown(rows)["events"] == []
    # -5% 기준으로는 이벤트
    result = compute_drawdown(rows, threshold=-0.05)
    assert len(result["events"]) == 1
    assert result["events"][0]["depth_pct"] == -7.0


def test_empty_input():
    assert compute_drawdown([]) == {
        "current_dd_pct": None,
        "series": [],
        "events": [],
    }


def test_single_row():
    result = compute_drawdown([("2024-01-01", 100.0)])
    assert result["current_dd_pct"] == 0.0
    assert result["events"] == []
    assert result["series"] == [
        {"time": "2024-01-01", "close": 100.0, "dd_pct": 0.0}
    ]


def test_nonpositive_closes_ignored():
    rows = [
        ("2024-01-01", 100.0),
        ("2024-01-02", 0.0),
        ("2024-01-03", 80.0),
        ("2024-01-04", -5.0),
        ("2024-01-05", 110.0),
    ]
    result = compute_drawdown(rows)
    assert [p["time"] for p in result["series"]] == [
        "2024-01-01",
        "2024-01-03",
        "2024-01-05",
    ]
    assert len(result["events"]) == 1
    ev = result["events"][0]
    assert ev["trough_date"] == "2024-01-03"
    assert ev["depth_pct"] == -20.0
    assert ev["recovery_date"] == "2024-01-05"


def test_all_rows_invalid_treated_as_empty():
    rows = [("2024-01-01", 0.0), ("2024-01-02", -3.0)]
    assert compute_drawdown(rows) == {
        "current_dd_pct": None,
        "series": [],
        "events": [],
    }


def test_new_peak_then_decline_uses_new_peak():
    """신고점 갱신 직후 재하락 — 이벤트의 피크는 새 고점이어야 한다."""
    rows = [
        ("2024-01-01", 100.0),
        ("2024-01-05", 120.0),  # 신고점 (100→120은 낙폭 아님)
        ("2024-01-20", 96.0),   # 96/120 - 1 = -20%
        ("2024-02-10", 125.0),  # 회복 + 신고점
    ]
    result = compute_drawdown(rows)
    assert len(result["events"]) == 1
    ev = result["events"][0]
    assert ev["peak_date"] == "2024-01-05"
    assert ev["trough_date"] == "2024-01-20"
    assert ev["depth_pct"] == -20.0
    assert ev["recovery_date"] == "2024-02-10"
    assert ev["days_to_trough"] == days("2024-01-05", "2024-01-20") == 15


def test_days_are_calendar_days():
    rows = [
        ("2024-01-01", 100.0),
        ("2024-01-15", 80.0),
        ("2024-02-01", 100.0),
    ]
    ev = compute_drawdown(rows)["events"][0]
    assert ev["days_to_trough"] == (
        date.fromisoformat("2024-01-15") - date.fromisoformat("2024-01-01")
    ).days == 14
    assert ev["recovery_days"] == (
        date.fromisoformat("2024-02-01") - date.fromisoformat("2024-01-01")
    ).days == 31


def test_trough_tie_uses_first_occurrence():
    rows = [
        ("2024-01-01", 100.0),
        ("2024-01-05", 80.0),
        ("2024-01-10", 90.0),
        ("2024-01-15", 80.0),  # 동일 최저 — 첫 번째(01-05)가 trough
        ("2024-01-25", 110.0),
    ]
    ev = compute_drawdown(rows)["events"][0]
    assert ev["trough_date"] == "2024-01-05"
    assert ev["depth_pct"] == -20.0


def test_series_dd_pct_rounded_two_decimals():
    rows = [("2024-01-01", 3.0), ("2024-01-02", 2.0)]
    result = compute_drawdown(rows)
    assert result["series"][1]["dd_pct"] == -33.33
    assert result["current_dd_pct"] == -33.33
    assert result["events"][0]["depth_pct"] == -33.33
