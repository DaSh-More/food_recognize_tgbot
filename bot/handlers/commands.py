"""Команды /start /help /goal /clear."""
import logging

from aiogram import F, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from .. import database

logger = logging.getLogger(__name__)
router = Router()

HELP_TEXT = (
    "🤖 <b>Бот подсчёта БЖУ по фото</b>\n\n"
    "📸 Пришлите фото блюда — я распознаю продукты и посчитаю белки, жиры, "
    "углеводы и калории.\n\n"
    "<b>Как фотографировать:</b>\n"
    "• сверху, чтобы было видно всю тарелку\n"
    "• при хорошем освещении\n"
    "• без перекрытий продуктов\n\n"
    "<b>Уточнить массу:</b> после распознавания отправьте число в граммах — "
    "пересчитаю последний приём.\n\n"
    "<b>Команды:</b>\n"
    "/today — сводка за сегодня\n"
    "/week — график за 7 дней\n"
    "/history — последние приёмы\n"
    "/goal — установить цели (например: /goal 110 80 260 2200)\n"
    "/clear — очистить историю за сегодня\n"
    "/help — эта справка"
)


@router.message(CommandStart())
async def cmd_start(message: Message) -> None:
    await message.answer(
        "👋 Привет! Я считаю БЖУ по фото блюда.\n\n"
        "Пришлите фотографию блюда (сверху, при хорошем освещении), "
        "и я распознаю продукты и посчитаю калории.\n\n"
        "Подробнее — /help"
    )


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await message.answer(HELP_TEXT)


@router.message(Command("goal"))
async def cmd_goal(message: Message, command: CommandObject) -> None:
    args = (command.args or "").split()
    usage = (
        "Укажите цели так: <code>/goal белки жиры углеводы [калории]</code>\n"
        "Например: <code>/goal 110 80 260 2200</code>\n"
        "Если калории не указать — посчитаю по формуле Атуотера."
    )
    if len(args) not in (3, 4):
        await message.answer(usage)
        return
    try:
        values = [float(a.replace(",", ".")) for a in args]
    except ValueError:
        await message.answer("Цели должны быть числами.\n\n" + usage)
        return
    if any(v < 0 for v in values):
        await message.answer("Цели не могут быть отрицательными.\n\n" + usage)
        return
    protein, fat, carbs = values[0], values[1], values[2]
    calories = values[3] if len(values) == 4 else 4 * protein + 9 * fat + 4 * carbs
    await database.set_goals(message.from_user.id, protein, fat, carbs, calories)
    await message.answer(
        "✅ Цели сохранены:\n"
        f"🥩 Белки: <b>{protein:.0f}</b> г\n"
        f"🧈 Жиры: <b>{fat:.0f}</b> г\n"
        f"🌾 Углеводы: <b>{carbs:.0f}</b> г\n"
        f"🔥 Калории: <b>{calories:.0f}</b> ккал"
    )


@router.message(Command("clear"))
async def cmd_clear(message: Message) -> None:
    kb = InlineKeyboardBuilder()
    kb.button(text="Да, очистить", callback_data="clear_confirm")
    kb.button(text="Отмена", callback_data="clear_cancel")
    await message.answer(
        "⚠️ Удалить все приёмы за сегодня?", reply_markup=kb.as_markup()
    )


@router.callback_query(F.data == "clear_confirm")
async def clear_confirm(callback: CallbackQuery) -> None:
    deleted = await database.clear_today(callback.from_user.id)
    await callback.message.edit_text(f"🗑 Удалено приёмов за сегодня: {deleted}.")
    await callback.answer()


@router.callback_query(F.data == "clear_cancel")
async def clear_cancel(callback: CallbackQuery) -> None:
    await callback.message.edit_text("Отменено.")
    await callback.answer()
