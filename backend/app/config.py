from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent  # backend/
DATA_DIR = BASE_DIR / "data"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(BASE_DIR.parent / ".env"), str(BASE_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = f"sqlite:///{DATA_DIR / 'app.db'}"

    kis_app_key: str = ""
    kis_app_secret: str = ""
    kis_account_no: str = ""
    kis_env: str = "paper"  # paper | real

    toss_client_id: str = ""
    toss_client_secret: str = ""
    toss_account_seq: str = ""  # 비우면 GET /api/v1/accounts로 자동 선택
    # 공식 스펙 확인됨 (openapi.tossinvest.com/openapi-docs/latest/openapi.json)
    toss_base_url: str = "https://openapi.tossinvest.com"
    toss_balance_path: str = "/api/v1/holdings"

    dart_api_key: str = ""
    finnhub_api_key: str = ""

    # KRX data.krx.co.kr 로그인 (pykrx 일별 PER/PBR용 — 무료 계정)
    krx_id: str = ""
    krx_pw: str = ""

    # AI 금융 멘토 — Anthropic/OpenAI 중 키 있는 쪽 사용 (ai_provider로 강제 가능)
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-opus-4-8"
    openai_api_key: str = ""
    openai_model: str = "gpt-5.5"
    ai_provider: str = "auto"  # auto | anthropic | openai
    # 속보 스크리닝용 저가 모델 (메시지당 수원 수준)
    anthropic_screening_model: str = "claude-haiku-4-5"
    openai_screening_model: str = "gpt-5-mini"

    # 텔레그램 속보 파이프 (Telethon — 사용자 계정 API)
    telegram_api_id: str = ""
    telegram_api_hash: str = ""
    telegram_channels: str = ""  # @핸들 쉼표구분
    telegram_bot_token: str = ""  # 전용 멘토 봇 (BotFather 발급) — 있으면 봇 채팅 활성

    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    @property
    def kis_rest_base(self) -> str:
        if self.kis_env == "real":
            return "https://openapi.koreainvestment.com:9443"
        return "https://openapivts.koreainvestment.com:29443"

    @property
    def kis_ws_url(self) -> str:
        if self.kis_env == "real":
            return "ws://ops.koreainvestment.com:21000"
        return "ws://ops.koreainvestment.com:31000"

    @property
    def kis_rate_per_sec(self) -> int:
        return 15 if self.kis_env == "real" else 2

    @property
    def has_kis(self) -> bool:
        return bool(self.kis_app_key and self.kis_app_secret)

    @property
    def has_toss(self) -> bool:
        return bool(self.toss_client_id and self.toss_client_secret)

    @property
    def has_dart(self) -> bool:
        return bool(self.dart_api_key)

    @property
    def has_finnhub(self) -> bool:
        return bool(self.finnhub_api_key)

    @property
    def has_anthropic(self) -> bool:
        return bool(self.anthropic_api_key)

    @property
    def telegram_channel_list(self) -> list[str]:
        return [c.strip() for c in self.telegram_channels.split(",") if c.strip()]

    @property
    def has_telegram(self) -> bool:
        return bool(self.telegram_api_id and self.telegram_api_hash and self.telegram_channel_list)

    @property
    def has_telegram_bot(self) -> bool:
        return bool(self.telegram_api_id and self.telegram_api_hash and self.telegram_bot_token)

    @property
    def ai_screening_model(self) -> str | None:
        backend = self.ai_backend
        if backend == "anthropic":
            return self.anthropic_screening_model
        if backend == "openai":
            return self.openai_screening_model
        return None

    @property
    def has_openai(self) -> bool:
        return bool(self.openai_api_key)

    @property
    def ai_backend(self) -> str | None:
        """실제 사용할 AI 프로바이더. auto면 anthropic 우선."""
        if self.ai_provider == "anthropic":
            return "anthropic" if self.has_anthropic else None
        if self.ai_provider == "openai":
            return "openai" if self.has_openai else None
        if self.has_anthropic:
            return "anthropic"
        if self.has_openai:
            return "openai"
        return None

    @property
    def has_ai(self) -> bool:
        return self.ai_backend is not None

    @property
    def ai_model_name(self) -> str | None:
        backend = self.ai_backend
        if backend == "anthropic":
            return self.anthropic_model
        if backend == "openai":
            return self.openai_model
        return None


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
