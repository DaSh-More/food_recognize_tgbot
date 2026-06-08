"""Чтение и валидация переменных окружения."""
import os

from dotenv import load_dotenv

load_dotenv()


def _get(name: str, default: str | None = None, required: bool = False) -> str | None:
    value = os.getenv(name, default)
    if required and not value:
        raise RuntimeError(f"Не задана обязательная переменная окружения: {name}")
    return value


BOT_TOKEN: str = _get("BOT_TOKEN", required=True)
HF_SPACE: str = _get("HF_SPACE", required=True)
DB_PATH: str = _get("DB_PATH", "data/bot.db")

CONF_THRESHOLD: float = float(_get("CONF_THRESHOLD", "0.5"))
DEFAULT_PORTION_G: int = int(_get("DEFAULT_PORTION_G", "250"))
HF_TIMEOUT: int = int(_get("HF_TIMEOUT", "30"))

USE_PROXY: bool = _get("USE_PROXY", "false").lower() in ("1", "true", "yes", "on")
PROXY_SOCKS: str = _get("PROXY_SOCKS", "socks5://127.0.0.1:10808")
PROXY_HTTP: str = _get("PROXY_HTTP", "http://127.0.0.1:10809")
