"""Слой данных SQLite через aiosqlite: дневник питания и цели."""
import json
import os
from datetime import date, timedelta

import aiosqlite

from . import config

DEFAULT_GOALS = {"protein": 100.0, "fat": 70.0, "carbs": 250.0, "calories": 2000.0}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    detections TEXT,
    mass_g REAL,
    protein REAL,
    fat REAL,
    carbs REAL,
    calories REAL
);
CREATE TABLE IF NOT EXISTS goals (
    user_id INTEGER PRIMARY KEY,
    protein REAL DEFAULT 100,
    fat REAL DEFAULT 70,
    carbs REAL DEFAULT 250,
    calories REAL DEFAULT 2000
);
CREATE INDEX IF NOT EXISTS idx_meals_user_date ON meals(user_id, created_at);
"""


async def init_db() -> None:
    os.makedirs(os.path.dirname(config.DB_PATH) or ".", exist_ok=True)
    async with aiosqlite.connect(config.DB_PATH) as db:
        await db.executescript(_SCHEMA)
        await db.commit()


async def save_meal(user_id: int, detections: list, nutrients: dict, mass_g: float) -> int:
    async with aiosqlite.connect(config.DB_PATH) as db:
        cur = await db.execute(
            "INSERT INTO meals (user_id, detections, mass_g, protein, fat, carbs, calories) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                user_id,
                json.dumps(detections, ensure_ascii=False),
                mass_g,
                nutrients["protein"],
                nutrients["fat"],
                nutrients["carbs"],
                nutrients["calories"],
            ),
        )
        await db.commit()
        return cur.lastrowid


async def get_today_summary(user_id: int) -> dict:
    async with aiosqlite.connect(config.DB_PATH) as db:
        cur = await db.execute(
            "SELECT COALESCE(SUM(protein),0), COALESCE(SUM(fat),0), "
            "COALESCE(SUM(carbs),0), COALESCE(SUM(calories),0), COUNT(*) "
            "FROM meals WHERE user_id=? AND date(created_at,'localtime')=date('now','localtime')",
            (user_id,),
        )
        row = await cur.fetchone()
    return {
        "protein": row[0] or 0.0,
        "fat": row[1] or 0.0,
        "carbs": row[2] or 0.0,
        "calories": row[3] or 0.0,
        "meals_count": row[4] or 0,
    }


async def get_week(user_id: int) -> list[tuple[str, float]]:
    async with aiosqlite.connect(config.DB_PATH) as db:
        cur = await db.execute(
            "SELECT date(created_at,'localtime') d, COALESCE(SUM(calories),0) "
            "FROM meals WHERE user_id=? "
            "AND date(created_at,'localtime') >= date('now','localtime','-6 days') "
            "GROUP BY d",
            (user_id,),
        )
        rows = await cur.fetchall()
    by_date = {r[0]: r[1] for r in rows}
    today = date.today()
    result = []
    for i in range(6, -1, -1):
        d = (today - timedelta(days=i)).isoformat()
        result.append((d, by_date.get(d, 0.0)))
    return result


async def get_history(user_id: int, limit: int = 10) -> list[dict]:
    async with aiosqlite.connect(config.DB_PATH) as db:
        cur = await db.execute(
            "SELECT created_at, detections, mass_g, calories, protein, fat, carbs "
            "FROM meals WHERE user_id=? ORDER BY id DESC LIMIT ?",
            (user_id, limit),
        )
        rows = await cur.fetchall()
    history = []
    for r in rows:
        history.append({
            "created_at": r[0],
            "detections": json.loads(r[1]) if r[1] else [],
            "mass_g": r[2] or 0.0,
            "calories": r[3] or 0.0,
            "protein": r[4] or 0.0,
            "fat": r[5] or 0.0,
            "carbs": r[6] or 0.0,
        })
    return history


async def clear_today(user_id: int) -> int:
    async with aiosqlite.connect(config.DB_PATH) as db:
        cur = await db.execute(
            "DELETE FROM meals WHERE user_id=? AND date(created_at,'localtime')=date('now','localtime')",
            (user_id,),
        )
        await db.commit()
        return cur.rowcount


async def get_goals(user_id: int) -> dict:
    async with aiosqlite.connect(config.DB_PATH) as db:
        cur = await db.execute(
            "SELECT protein, fat, carbs, calories FROM goals WHERE user_id=?",
            (user_id,),
        )
        row = await cur.fetchone()
    if row is None:
        return dict(DEFAULT_GOALS)
    return {"protein": row[0], "fat": row[1], "carbs": row[2], "calories": row[3]}


async def set_goals(user_id: int, protein: float, fat: float, carbs: float, calories: float) -> None:
    async with aiosqlite.connect(config.DB_PATH) as db:
        await db.execute(
            "INSERT INTO goals (user_id, protein, fat, carbs, calories) "
            "VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET "
            "protein=excluded.protein, fat=excluded.fat, "
            "carbs=excluded.carbs, calories=excluded.calories",
            (user_id, protein, fat, carbs, calories),
        )
        await db.commit()


async def get_last_meal(user_id: int) -> dict | None:
    async with aiosqlite.connect(config.DB_PATH) as db:
        cur = await db.execute(
            "SELECT id, detections, mass_g FROM meals "
            "WHERE user_id=? AND date(created_at,'localtime')=date('now','localtime') "
            "ORDER BY id DESC LIMIT 1",
            (user_id,),
        )
        row = await cur.fetchone()
    if row is None:
        return None
    return {
        "id": row[0],
        "detections": json.loads(row[1]) if row[1] else [],
        "mass_g": row[2] or 0.0,
    }


async def update_last_meal_mass(meal_id: int, mass_g: float, nutrients: dict) -> None:
    async with aiosqlite.connect(config.DB_PATH) as db:
        await db.execute(
            "UPDATE meals SET mass_g=?, protein=?, fat=?, carbs=?, calories=? WHERE id=?",
            (
                mass_g,
                nutrients["protein"],
                nutrients["fat"],
                nutrients["carbs"],
                nutrients["calories"],
                meal_id,
            ),
        )
        await db.commit()
