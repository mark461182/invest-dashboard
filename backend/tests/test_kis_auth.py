"""KISAuth 토큰 발급/파일캐시 테스트 (httpx.MockTransport)."""

import json
import time

import httpx
import pytest

from app.services.kis.auth import KISAuth
from app.services.kis.client import KISError, KISNotConfigured


def make_auth(tmp_path, handler, env: str = "paper") -> KISAuth:
    return KISAuth(
        app_key="test-app-key",
        app_secret="test-app-secret",
        env=env,
        base_url="https://kis.test",
        cache_path=tmp_path / "kis_token.json",
        transport=httpx.MockTransport(handler),
    )


def token_handler(counter: dict, token: str = "tok-1", expires_in: int = 86400):
    def handler(request: httpx.Request) -> httpx.Response:
        counter["n"] += 1
        assert request.url.path == "/oauth2/tokenP"
        body = json.loads(request.content)
        assert body["grant_type"] == "client_credentials"
        assert body["appkey"] == "test-app-key"
        return httpx.Response(
            200,
            json={"access_token": token, "expires_in": expires_in, "token_type": "Bearer"},
        )

    return handler


def write_cache(tmp_path, **kwargs) -> None:
    (tmp_path / "kis_token.json").write_text(json.dumps(kwargs), encoding="utf-8")


async def test_initial_issue_creates_file_cache(tmp_path):
    counter = {"n": 0}
    auth = make_auth(tmp_path, token_handler(counter))
    token = await auth.get_access_token()
    await auth.aclose()

    assert token == "tok-1"
    assert counter["n"] == 1
    cache = json.loads((tmp_path / "kis_token.json").read_text(encoding="utf-8"))
    assert cache["access_token"] == "tok-1"
    assert cache["env"] == "paper"
    assert cache["expires_at"] > time.time() + 80000  # ~24h 유효


async def test_valid_cache_skips_http(tmp_path):
    write_cache(
        tmp_path, access_token="cached-tok", expires_at=time.time() + 7200, env="paper"
    )
    counter = {"n": 0}
    auth = make_auth(tmp_path, token_handler(counter, token="should-not-be-issued"))
    token = await auth.get_access_token()
    await auth.aclose()

    assert token == "cached-tok"
    assert counter["n"] == 0  # HTTP 호출 없음


async def test_refresh_when_expiring_soon(tmp_path):
    # 만료까지 1시간 미만 → 재발급
    write_cache(
        tmp_path, access_token="old-tok", expires_at=time.time() + 1800, env="paper"
    )
    counter = {"n": 0}
    auth = make_auth(tmp_path, token_handler(counter, token="new-tok"))
    token = await auth.get_access_token()
    await auth.aclose()

    assert token == "new-tok"
    assert counter["n"] == 1
    cache = json.loads((tmp_path / "kis_token.json").read_text(encoding="utf-8"))
    assert cache["access_token"] == "new-tok"


async def test_env_change_invalidates_cache(tmp_path):
    # paper 캐시(아직 유효)가 있어도 env=real이면 무효 → 재발급
    write_cache(
        tmp_path, access_token="paper-tok", expires_at=time.time() + 86000, env="paper"
    )
    counter = {"n": 0}
    auth = make_auth(tmp_path, token_handler(counter, token="real-tok"), env="real")
    token = await auth.get_access_token()
    await auth.aclose()

    assert token == "real-tok"
    assert counter["n"] == 1
    cache = json.loads((tmp_path / "kis_token.json").read_text(encoding="utf-8"))
    assert cache["env"] == "real"


async def test_rate_limited_egw00133_raises_kis_error(tmp_path):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            403,
            json={
                "error_code": "EGW00133",
                "error_description": "접근토큰 발급 잠시 후 다시 시도하세요(1분당 1회)",
            },
        )

    auth = make_auth(tmp_path, handler)
    with pytest.raises(KISError, match="60초"):
        await auth.get_access_token()
    await auth.aclose()


async def test_force_refresh_bypasses_cache(tmp_path):
    write_cache(
        tmp_path, access_token="cached-tok", expires_at=time.time() + 86000, env="paper"
    )
    counter = {"n": 0}
    auth = make_auth(tmp_path, token_handler(counter, token="forced-tok"))
    token = await auth.get_access_token(force=True)
    await auth.aclose()

    assert token == "forced-tok"
    assert counter["n"] == 1


async def test_approval_key_issued_then_cached(tmp_path):
    counter = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        counter["n"] += 1
        assert request.url.path == "/oauth2/Approval"
        body = json.loads(request.content)
        assert body["secretkey"] == "test-app-secret"
        return httpx.Response(200, json={"approval_key": "appr-1"})

    auth = make_auth(tmp_path, handler)
    key1 = await auth.get_approval_key()
    key2 = await auth.get_approval_key()  # 캐시 사용
    await auth.aclose()

    assert key1 == key2 == "appr-1"
    assert counter["n"] == 1
    cache = json.loads((tmp_path / "kis_token.json").read_text(encoding="utf-8"))
    assert cache["approval_key"] == "appr-1"


async def test_missing_keys_raise_not_configured(tmp_path):
    auth = KISAuth(
        app_key="",
        app_secret="",
        env="paper",
        base_url="https://kis.test",
        cache_path=tmp_path / "kis_token.json",
    )
    with pytest.raises(KISNotConfigured):
        await auth.get_access_token()
    with pytest.raises(KISNotConfigured):
        await auth.get_approval_key()
