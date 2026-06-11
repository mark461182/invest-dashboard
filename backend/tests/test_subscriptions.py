"""plan_registrations 순수 로직 + KISRealtime.sync KR 필터 테스트."""

from app.services.hub import DesiredSub
from app.services.kis.subscriptions import (
    KIND_TR_ID,
    KISRealtime,
    Registration,
    plan_registrations,
)


def reg(code: str, kind: str = "price") -> Registration:
    return Registration(code, kind)


# ---------------------------------------------------------------- pure logic
def test_all_fit_within_capacity():
    desired = [
        DesiredSub("005930", True, 0),
        DesiredSub("000660", False, 1),
        DesiredSub("035420", False, 2),
    ]
    plan = plan_registrations(desired, current=set())
    assert plan == {
        reg("005930", "price"),
        reg("005930", "orderbook"),
        reg("000660", "price"),
        reg("035420", "price"),
    }


def test_price_preferred_over_orderbook():
    # 같은 우선순위에서 슬롯이 부족하면 price가 orderbook보다 먼저 배정된다.
    desired = [
        DesiredSub("111111", True, 0),
        DesiredSub("222222", True, 0),
        DesiredSub("333333", True, 0),
    ]
    plan = plan_registrations(desired, current=set(), max_slots=4)
    assert reg("111111", "price") in plan
    assert reg("222222", "price") in plan
    assert reg("333333", "price") in plan
    # 남는 1슬롯엔 코드순으로 첫 orderbook
    assert reg("111111", "orderbook") in plan
    assert len(plan) == 4


def test_over_capacity_drops_low_priority_first():
    # priority 1(워치리스트) 30개 + priority 2(포트폴리오) 20개 = 50 후보 → 41슬롯
    watch = [DesiredSub(f"{i:06d}", False, 1) for i in range(30)]
    port = [DesiredSub(f"{100 + i:06d}", False, 2) for i in range(20)]
    plan = plan_registrations(watch + port, current=set())
    assert len(plan) == 41
    # priority 1은 전부 포함
    for d in watch:
        assert reg(d.code) in plan
    # priority 2는 코드순 앞 11개만
    kept_p2 = sorted(r.code for r in plan if r.code >= "000100")
    assert kept_p2 == [f"{100 + i:06d}" for i in range(11)]


def test_same_priority_prefers_existing_registrations():
    # 같은 우선순위에선 current에 이미 있는 등록이 유지된다(churn 최소화).
    desired = [DesiredSub(c, False, 1) for c in ["000001", "000002", "000003", "000004", "000005"]]
    current = {reg("000004"), reg("000005")}
    plan = plan_registrations(desired, current=current, max_slots=3)
    assert reg("000004") in plan
    assert reg("000005") in plan
    # 나머지 1슬롯은 코드순 첫 신규
    assert plan == {reg("000004"), reg("000005"), reg("000001")}


def test_detail_change_releases_old_orderbook():
    # detail 종목이 005930 → 000660으로 바뀌면 이전 detail의 orderbook은 계획에서 빠진다.
    current = {reg("005930", "price"), reg("005930", "orderbook")}
    desired = [
        DesiredSub("000660", True, 0),  # 새 detail
        DesiredSub("005930", False, 1),  # 워치리스트로 강등
    ]
    plan = plan_registrations(desired, current=current)
    assert reg("000660", "price") in plan
    assert reg("000660", "orderbook") in plan
    assert reg("005930", "price") in plan
    assert reg("005930", "orderbook") not in plan


def test_empty_desired_returns_empty_set():
    current = {reg("005930"), reg("005930", "orderbook")}
    assert plan_registrations([], current=current) == set()


def test_orderbook_only_for_flagged_desired():
    desired = [
        DesiredSub("005930", True, 0),
        DesiredSub("000660", False, 0),
        DesiredSub("035420", False, 1),
    ]
    plan = plan_registrations(desired, current=set())
    orderbooks = {r.code for r in plan if r.kind == "orderbook"}
    assert orderbooks == {"005930"}


def test_max_slots_boundary_exactly_41():
    # 후보가 정확히 41개면 전부 포함
    desired = [DesiredSub(f"{i:06d}", False, 1) for i in range(41)]
    plan = plan_registrations(desired, current=set())
    assert len(plan) == 41
    assert plan == {reg(f"{i:06d}") for i in range(41)}

    # 42개면 41개로 잘리고, 같은 우선순위에선 코드가 가장 큰 후보가 탈락
    desired42 = [DesiredSub(f"{i:06d}", False, 1) for i in range(42)]
    plan42 = plan_registrations(desired42, current=set())
    assert len(plan42) == 41
    assert reg("000041") not in plan42


def test_duplicate_codes_use_best_priority():
    # 같은 코드가 여러 우선순위로 들어오면 가장 낮은 숫자(높은 우선순위)가 적용된다.
    low = [DesiredSub(f"{i:06d}", False, 1) for i in range(41)]
    dup = [DesiredSub("000040", False, 2), DesiredSub("999999", False, 2)]
    plan = plan_registrations(low + dup, current=set())
    assert len(plan) == 41
    assert reg("000040") in plan  # priority 1로 승급되어 생존
    assert reg("999999") not in plan


# ---------------------------------------------------------------- sync (fakes)
class FakeWS:
    def __init__(self) -> None:
        self.connected = False
        self.subscribed: list[tuple[str, str]] = []
        self.unsubscribed: list[tuple[str, str]] = []

    async def ensure_connected(self) -> None:
        self.connected = True

    async def subscribe(self, tr_id: str, tr_key: str) -> None:
        self.subscribed.append((tr_id, tr_key))

    async def unsubscribe(self, tr_id: str, tr_key: str) -> None:
        self.unsubscribed.append((tr_id, tr_key))

    async def close(self) -> None:
        self.connected = False


class FakeHub:
    def __init__(self) -> None:
        self.quotes: list = []

    async def broadcast_quote(self, code, data):
        self.quotes.append((code, data))

    async def broadcast_orderbook(self, code, data):
        pass

    async def broadcast_trade(self, code, data):
        pass


async def _drain_connect(rt: KISRealtime) -> None:
    """sync가 띄운 백그라운드 연결 태스크 완료 대기 (새 라이프사이클)."""
    if rt._connect_task is not None:
        await rt._connect_task


async def test_sync_filters_out_us_codes(monkeypatch):
    monkeypatch.setattr("app.services.kis.subscriptions.is_krx_open", lambda: True)
    ws = FakeWS()
    rt = KISRealtime(FakeHub(), ws=ws)
    await rt.sync(
        [
            DesiredSub("005930", False, 1),
            DesiredSub("AAPL", False, 1),  # US — KIS에선 무시
            DesiredSub("035420", True, 0),
        ]
    )
    await _drain_connect(rt)
    codes = {key for _, key in ws.subscribed}
    assert "AAPL" not in codes
    assert (KIND_TR_ID["price"], "005930") in ws.subscribed
    assert (KIND_TR_ID["price"], "035420") in ws.subscribed
    assert (KIND_TR_ID["orderbook"], "035420") in ws.subscribed
    assert len(ws.subscribed) == 3


async def test_sync_empty_desired_unsubscribes_all(monkeypatch):
    monkeypatch.setattr("app.services.kis.subscriptions.is_krx_open", lambda: True)
    ws = FakeWS()
    rt = KISRealtime(FakeHub(), ws=ws)
    await rt.sync([DesiredSub("005930", True, 0)])
    await _drain_connect(rt)
    assert len(ws.subscribed) == 2
    await rt.sync([])
    assert (KIND_TR_ID["price"], "005930") in ws.unsubscribed
    assert (KIND_TR_ID["orderbook"], "005930") in ws.unsubscribed
    assert rt._current == set()


async def test_sync_off_hours_defers_connection(monkeypatch):
    """장외엔 연결을 만들지 않고 계획만 보관 — 게이트가 개장 시 연결한다."""
    monkeypatch.setattr("app.services.kis.subscriptions.is_krx_open", lambda: False)
    ws = FakeWS()
    rt = KISRealtime(FakeHub(), ws=ws)
    await rt.sync([DesiredSub("005930", True, 0)])
    assert ws.connected is False
    assert ws.subscribed == []
    assert len(rt._target) == 2  # 계획은 보관됨
    assert rt._current == set()
