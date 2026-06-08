"""Команды /today /week /history."""
import logging
import os
import tempfile

import matplotlib

matplotlib.use("Agg")  # без GUI-бэкенда — до импорта pyplot
import matplotlib.pyplot as plt  # noqa: E402

from aiogram import Router  # noqa: E402
from aiogram.filters import Command  # noqa: E402
from aiogram.types import FSInputFile, Message  # noqa: E402

from .. import database  # noqa: E402
from ..formatting import format_history, format_today  # noqa: E402

logger = logging.getLogger(__name__)
router = Router()


@router.message(Command("today"))
async def cmd_today(message: Message) -> None:
    summary = await database.get_today_summary(message.from_user.id)
    goals = await database.get_goals(message.from_user.id)
    await message.answer(format_today(summary, goals))


@router.message(Command("history"))
async def cmd_history(message: Message) -> None:
    meals = await database.get_history(message.from_user.id, limit=10)
    await message.answer(format_history(meals))


@router.message(Command("week"))
async def cmd_week(message: Message) -> None:
    week = await database.get_week(message.from_user.id)
    labels = [d[5:] for d, _ in week]  # MM-DD
    values = [cal for _, cal in week]

    tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
    tmp.close()
    try:
        fig, ax = plt.subplots(figsize=(8, 4))
        try:
            ax.bar(labels, values, color="#4caf50")
            ax.set_title("Калории за последние 7 дней")
            ax.set_ylabel("ккал")
            ax.grid(axis="y", alpha=0.3)
            fig.tight_layout()
            fig.savefig(tmp.name, dpi=110)
        finally:
            plt.close(fig)

        total = sum(values)
        await message.answer_photo(
            FSInputFile(tmp.name),
            caption=f"📈 За 7 дней: <b>{total:.0f}</b> ккал, "
            f"в среднем <b>{total / 7:.0f}</b> ккал/день.",
        )
    finally:
        if os.path.exists(tmp.name):
            os.unlink(tmp.name)
