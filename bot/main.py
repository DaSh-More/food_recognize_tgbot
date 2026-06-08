"""Точка входа: сборка Dispatcher, опциональный прокси, запуск polling."""
import asyncio
import logging
import os

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.enums import ParseMode

from . import config, database
from .hf_client import HFClient
from .handlers import commands, history, photos

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    force=True,  # импорты хендлеров (matplotlib/gradio) уже трогают root-логгер;
    # без force basicConfig стал бы no-op и INFO-логи бы подавлялись
)
logger = logging.getLogger(__name__)


def build_bot() -> Bot:
    session = AiohttpSession(proxy=config.PROXY_SOCKS) if config.USE_PROXY else None
    if config.USE_PROXY:
        logger.info("USE_PROXY=true → aiogram через SOCKS5 %s", config.PROXY_SOCKS)
    return Bot(
        token=config.BOT_TOKEN,
        session=session,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )


def build_hf_client() -> HFClient:
    # env-прокси для gradio_client/httpx ДО создания Client
    if config.USE_PROXY:
        os.environ["HTTP_PROXY"] = config.PROXY_HTTP
        os.environ["HTTPS_PROXY"] = config.PROXY_HTTP
        logger.info("USE_PROXY=true → gradio_client через HTTP %s", config.PROXY_HTTP)
    return HFClient(config.HF_SPACE, config.CONF_THRESHOLD, config.HF_TIMEOUT)


async def main() -> None:
    bot = build_bot()
    photos.set_hf_client(build_hf_client())

    dp = Dispatcher()
    # Порядок важен: числовое уточнение массы (photos) не должно перехватываться.
    dp.include_router(commands.router)
    dp.include_router(photos.router)
    dp.include_router(history.router)

    await database.init_db()
    await bot.delete_webhook(drop_pending_updates=True)
    logger.info("Бот запущен (long polling).")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
