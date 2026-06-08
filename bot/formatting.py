"""Чистые функции форматирования ответов (HTML, parse_mode=HTML)."""
from .nutrients import RU_NAMES


def progress_bar(current: float, target: float, width: int = 10) -> str:
    ratio = min(current / target, 1.0) if target > 0 else 0
    filled = int(ratio * width)
    return "▰" * filled + "▱" * (width - filled)


def format_meal(detections: list[dict], nutrients: dict, mass_g: float) -> str:
    lines = ["🍽 <b>Распознанные продукты:</b>"]
    for d in detections:
        name = RU_NAMES.get(d.get("class"), d.get("class"))
        share = round(d.get("area_ratio", 0.0) * 100)
        conf = round(d.get("confidence", 0.0) * 100)
        lines.append(f"• {name} ({share}%, уверенность {conf}%)")

    lines.append("")
    lines.append(f"📊 <b>На порцию {round(mass_g)} г:</b>")
    lines.append(f"🥩 Белки: <b>{nutrients['protein']:.1f}</b> г")
    lines.append(f"🧈 Жиры: <b>{nutrients['fat']:.1f}</b> г")
    lines.append(f"🌾 Углеводы: <b>{nutrients['carbs']:.1f}</b> г")
    lines.append(f"🔥 Калории: <b>{round(nutrients['calories'])}</b> ккал")
    lines.append("")
    lines.append("Чтобы уточнить массу порции, отправьте число в граммах.")
    return "\n".join(lines)


def format_today(summary: dict, goals: dict) -> str:
    rows = [
        ("🔥 Калории", "calories", "ккал"),
        ("🥩 Белки", "protein", "г"),
        ("🧈 Жиры", "fat", "г"),
        ("🌾 Углеводы", "carbs", "г"),
    ]
    lines = [f"📊 <b>Сегодня</b> (приёмов: {summary.get('meals_count', 0)})", ""]
    for label, key, unit in rows:
        cur = summary.get(key, 0.0)
        tgt = goals.get(key, 0.0)
        bar = progress_bar(cur, tgt)
        lines.append(f"{label}: <b>{cur:.0f}</b>/{tgt:.0f} {unit}\n{bar}")
    return "\n".join(lines)


def format_history(meals: list[dict]) -> str:
    if not meals:
        return "История пуста. Пришлите фото блюда, чтобы добавить приём."
    lines = ["🕘 <b>Последние приёмы:</b>", ""]
    for m in meals:
        names = ", ".join(
            RU_NAMES.get(d.get("class"), d.get("class")) for d in m["detections"]
        ) or "—"
        lines.append(
            f"<b>{m['created_at']}</b> — {names}\n"
            f"  {m['mass_g']:.0f} г · {m['calories']:.0f} ккал "
            f"(Б{m['protein']:.0f}/Ж{m['fat']:.0f}/У{m['carbs']:.0f})"
        )
    return "\n".join(lines)
