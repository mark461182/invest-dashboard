"""KIS 인증: access_token / approval_key 발급 + 파일캐시.

캐시 파일(backend/data/kis_token.json):
    {"access_token": str, "expires_at": epoch초, "approval_key": str, "env": "paper"|"real"}
env(kis_env)가 바뀌면 캐시는 무효 처리된다.
"""

import asyncio
import json
import logging
import time
from pathlib import Path

import httpx

from ...config import DATA_DIR, settings
from .client import KISError, KISNotConfigured

logger = logging.getLogger(__name__)

# 만료까지 이 시간 미만 남으면 재발급
_REFRESH_MARGIN_SEC = 3600.0


class KISAuth:
    """KIS 토큰/approval_key 관리. 테스트를 위해 base_url/cache_path/transport 주입 가능."""

    def __init__(
        self,
        *,
        app_key: str | None = None,
        app_secret: str | None = None,
        env: str | None = None,
        base_url: str | None = None,
        cache_path: str | Path | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._app_key = app_key if app_key is not None else settings.kis_app_key
        self._app_secret = app_secret if app_secret is not None else settings.kis_app_secret
        self._env = env if env is not None else settings.kis_env
        self._base_url = (base_url if base_url is not None else settings.kis_rest_base).rstrip("/")
        self._cache_path = Path(cache_path) if cache_path is not None else DATA_DIR / "kis_token.json"
        self._transport = transport
        self._client: httpx.AsyncClient | None = None
        self._lock = asyncio.Lock()

    # ---- http ------------------------------------------------------
    def _http(self) -> httpx.AsyncClient:
        """lazy 초기화 (모듈 임포트 시 부수효과 금지)."""
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(timeout=10.0, transport=self._transport)
        return self._client

    async def aclose(self) -> None:
        if self._client is not None and not self._client.is_closed:
            try:
                await self._client.aclose()
            except Exception:
                logger.debug("KISAuth client close 실패", exc_info=True)
        self._client = None

    # ---- cache -------------------------------------------------------
    def _load_cache(self) -> dict:
        try:
            with open(self._cache_path, encoding="utf-8") as f:
                cache = json.load(f)
        except (OSError, ValueError):
            return {}
        if not isinstance(cache, dict):
            return {}
        if cache.get("env") != self._env:  # env 전환 시 캐시 무효
            return {}
        return cache

    def _save_cache(self, cache: dict) -> None:
        cache["env"] = self._env
        try:
            self._cache_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self._cache_path, "w", encoding="utf-8") as f:
                json.dump(cache, f, ensure_ascii=False)
        except OSError:
            logger.warning("KIS 토큰 캐시 저장 실패: %s", self._cache_path, exc_info=True)

    def _require_keys(self) -> None:
        if not self._app_key or not self._app_secret:
            raise KISNotConfigured("KIS app key/secret 미설정")

    # ---- access token ------------------------------------------------
    async def get_access_token(self, force: bool = False) -> str:
        self._require_keys()
        async with self._lock:  # 동시 갱신 방지
            cache = self._load_cache()
            if not force:
                token = cache.get("access_token")
                expires_at = cache.get("expires_at")
                if token and isinstance(expires_at, (int, float)) and expires_at - time.time() > _REFRESH_MARGIN_SEC:
                    return str(token)

            try:
                resp = await self._http().post(
                    f"{self._base_url}/oauth2/tokenP",
                    json={
                        "grant_type": "client_credentials",
                        "appkey": self._app_key,
                        "appsecret": self._app_secret,
                    },
                )
            except httpx.HTTPError as e:
                raise KISError(f"KIS 토큰 발급 네트워크 오류: {e}") from e

            try:
                data = resp.json()
            except ValueError:
                data = {}

            err_code = str(data.get("error_code") or data.get("msg_cd") or "")
            if err_code == "EGW00133" or (
                resp.status_code in (403, 500) and "EGW00133" in resp.text
            ):
                raise KISError("토큰 발급 제한, 60초 후 재시도")

            token = data.get("access_token")
            if not token or resp.status_code >= 400:
                detail = data.get("error_description") or data.get("msg1") or resp.text[:200]
                raise KISError(f"KIS 토큰 발급 실패(HTTP {resp.status_code}): {detail}")

            expires_in = data.get("expires_in")
            try:
                expires_in = float(expires_in)
            except (TypeError, ValueError):
                expires_in = 86400.0
            cache["access_token"] = str(token)
            cache["expires_at"] = time.time() + expires_in
            self._save_cache(cache)
            logger.info("KIS access_token 발급 완료 (env=%s, %ds 유효)", self._env, int(expires_in))
            return str(token)

    # ---- approval key --------------------------------------------------
    # KIS 웹소켓 접속키는 유효기간(~24h)이 있다. 무기한 캐시하면 만료 후
    # 모든 구독이 조용히 거부되므로 발급 23시간 후엔 재발급한다.
    _APPROVAL_MAX_AGE_SEC = 23 * 3600

    async def get_approval_key(self) -> str:
        self._require_keys()
        async with self._lock:
            cache = self._load_cache()
            key = cache.get("approval_key")
            issued_at = cache.get("approval_issued_at")
            fresh = (
                isinstance(issued_at, (int, float))
                and time.time() - issued_at < self._APPROVAL_MAX_AGE_SEC
            )
            if key and fresh:
                return str(key)

            try:
                resp = await self._http().post(
                    f"{self._base_url}/oauth2/Approval",
                    json={
                        "grant_type": "client_credentials",
                        "appkey": self._app_key,
                        "secretkey": self._app_secret,
                    },
                )
            except httpx.HTTPError as e:
                raise KISError(f"KIS approval_key 발급 네트워크 오류: {e}") from e

            try:
                data = resp.json()
            except ValueError:
                data = {}
            key = data.get("approval_key")
            if not key or resp.status_code >= 400:
                raise KISError(f"KIS approval_key 발급 실패(HTTP {resp.status_code}): {resp.text[:200]}")

            cache["approval_key"] = str(key)
            cache["approval_issued_at"] = time.time()
            self._save_cache(cache)
            logger.info("KIS approval_key 발급 완료 (env=%s)", self._env)
            return str(key)


_auth: KISAuth | None = None


def get_auth() -> KISAuth:
    """싱글톤 KISAuth (settings 기반, lazy 생성)."""
    global _auth
    if _auth is None:
        _auth = KISAuth()
    return _auth
