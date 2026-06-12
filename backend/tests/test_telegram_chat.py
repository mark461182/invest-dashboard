"""텔레그램 양방향 멘토 채팅 — 루프 방지 필터 + 과거 대화 검색."""

from app.services.ai.mentor import _search_history
from app.services.ai.telegram_chat import _own_ids, _split, should_handle


def test_should_handle_plain_question():
    assert should_handle("PER이 뭐야?", is_forward=False, msg_id=999999)


def test_should_skip_own_markers():
    # 멘토 답장·알림 — 우리가 보낸 메시지는 질문이 아니다 (무한 루프 방지)
    assert not should_handle("🤖 사실: PER은...", is_forward=False, msg_id=1)
    assert not should_handle("🔔 삼성전자 310,000원 도달", is_forward=False, msg_id=2)


def test_should_skip_forward_and_empty():
    # 전달 메시지는 저장용 메모, 빈 텍스트(미디어)는 스킵
    assert not should_handle("뉴스 기사 본문", is_forward=True, msg_id=3)
    assert not should_handle("", is_forward=False, msg_id=4)


def test_should_skip_known_own_id():
    _own_ids.add(777)
    try:
        assert not should_handle("질문처럼 보여도 우리가 보낸 것", is_forward=False, msg_id=777)
    finally:
        _own_ids.discard(777)


def test_split_respects_telegram_limit():
    pieces = _split("a" * 9000)
    assert all(len(p) <= 4000 for p in pieces)
    assert "".join(pieces) == "a" * 9000


def test_search_history_returns_matches_shape():
    result = _search_history("존재하지않는키워드zzqq 두번째어절")
    assert isinstance(result.get("matches"), list)


def test_search_history_empty_query():
    assert "error" in _search_history("   ")
