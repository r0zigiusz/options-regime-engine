import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    ib_host: str = os.getenv("IB_HOST", "ib-gateway")
    ib_port: int = int(os.getenv("IB_PORT", "4004"))
    ib_client_id: int = int(os.getenv("IB_CLIENT_ID", "11"))
    market_data_type: int = int(os.getenv("IB_MARKET_DATA_TYPE", "1"))
    database_url: str = os.getenv("DATABASE_URL", "")
    telegram_token: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
    telegram_chat_id: str = os.getenv("TELEGRAM_CHAT_ID", "")
    app_tz: str = os.getenv("APP_TZ", "UTC")
    log_level: str = os.getenv("LOG_LEVEL", "INFO")


settings = Settings()
