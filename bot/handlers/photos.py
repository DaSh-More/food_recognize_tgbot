"""Приём фото, расчёт БЖУ, и уточнение массы порции числом."""
import logging
import os
import tempfile

from aiogram import F, Router
from aiogram.types import Message

from .. import config, database
from ..formatting import format_meal
from ..hf_client import HFClient
from ..nutrients import calculate_nutrients

logger = logging.getLogger(__name__)
router = Router()

MIN_MASS_G = 1
MAX_MASS_G = 5000

# Внедряется из main.py при сборке (один Client на процесс).
hf_client: HFClient | None = None


def set_hf_client(client: HFClient) -> None:
    global hf_client
    hf_client = client


@router.message(F.photo)
async def handle_photo(message: Message) -> None:
    await message.answer("⏳ Распознаю продукты на фото…")
    photo = message.photo[-1]  # максимальное разрешение
    tmp = tempfile.NamedTemporaryFile(suffix=".jpg", delete=False)
    tmp.close()
    try:
        try:
            await message.bot.download(photo, destination=tmp.name)
        except Exception as e:  # не удалось скачать фото у Telegram — бот не падает
            logger.exception("Ошибка скачивания фото: %s", e)
            await message.answer(
                "⚠️ Не удалось загрузить фото, попробуйте отправить его ещё раз."
            )
            return

        try:
            detections = await hf_client.detect(tmp.name)
        except Exception as e:  # сеть/таймаут/квота — бот не падает
            logger.exception("Ошибка обращения к HF Space: %s", e)
            await message.answer(
                "⚠️ Сервис распознавания временно недоступен, попробуйте позже."
            )
            return

        if not detections:
            await message.answer(
                "Не удалось распознать продукты. Сними при лучшем освещении и "
                "сверху, без перекрытий."
            )
            return

        nutrients = calculate_nutrients(detections, config.DEFAULT_PORTION_G)
        await database.save_meal(
            message.from_user.id, detections, nutrients, config.DEFAULT_PORTION_G
        )
        await message.answer(format_meal(detections, nutrients, config.DEFAULT_PORTION_G))
    finally:
        if os.path.exists(tmp.name):
            os.unlink(tmp.name)


@router.message(F.text.regexp(r"^\s*\d+\s*$"))
async def refine_mass(message: Message) -> None:
    mass_g = int(message.text.strip())
    if not (MIN_MASS_G <= mass_g <= MAX_MASS_G):
        await message.answer(
            f"Масса должна быть в диапазоне {MIN_MASS_G}–{MAX_MASS_G} г. "
            "Укажите другое число."
        )
        return
    last = await database.get_last_meal(message.from_user.id)
    if last is None:
        await message.answer(
            "Сначала пришлите фото блюда — затем можно уточнить массу числом."
        )
        return
    nutrients = calculate_nutrients(last["detections"], mass_g)
    await database.update_last_meal_mass(last["id"], mass_g, nutrients)
    await message.answer(format_meal(last["detections"], nutrients, mass_g))
