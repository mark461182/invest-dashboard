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

    # AI 금융 멘토 (Claude API)
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-opus-4-8"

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


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
