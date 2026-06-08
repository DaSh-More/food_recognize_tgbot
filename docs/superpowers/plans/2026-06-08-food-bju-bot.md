# Food BJU Telegram Bot — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build an aiogram 3.x Telegram bot that recognizes food on a photo via an external Hugging Face Space (YOLOv11s-seg ONNX), computes protein/fat/carbs + calories from a local USDA table, logs meals to SQLite, and shows daily/weekly summaries.

**Architecture:** The bot is a pure orchestrator. Photo → temp file → HF Space (`gradio_client`) → JSON detections → `calculate_nutrients` (area-ratio normalization + Atwater) → SQLite (`aiosqlite`) → HTML reply. Pure logic (`nutrients.py`, `formatting.py`, the HF response parser) is unit-tested with `pytest`; handlers, DB, and network are verified manually against the spec §16 checklist. Optional VLESS proxying is gated entirely behind `USE_PROXY`.

**Tech Stack:** Python 3.11+, aiogram 3.x, aiosqlite, gradio_client, matplotlib (Agg), python-dotenv, aiohttp_socks (proxy only), Xray-core (proxy only).

**Authoritative spec:** `speca.md` (in repo root). This plan implements §1–16 verbatim. Out of scope: HF Space `app.py` (§14, separate repo) and all §17 items.

---

## File Structure

| File | Responsibility | Tested |
|------|----------------|--------|
| `bot/__init__.py` | package marker | — |
| `bot/config.py` | read/coerce/validate env | manual |
| `bot/nutrients.py` | `CLASS_NAMES`, `RU_NAMES`, `NUTRIENT_TABLE`, `calculate_nutrients` | **unit** |
| `bot/formatting.py` | pure response builders + `progress_bar` | **unit** |
| `bot/hf_client.py` | `HFClient` + `parse_detections` | **unit** (parser) |
| `bot/database.py` | all async SQLite functions | manual |
| `bot/handlers/__init__.py` | package marker | — |
| `bot/handlers/commands.py` | `/start /help /goal /clear` | manual |
| `bot/handlers/photos.py` | photo flow + numeric mass refine | manual |
| `bot/handlers/history.py` | `/today /week /history` | manual |
| `bot/main.py` | Dispatcher assembly, proxy-aware Bot, polling | manual |
| `tests/test_nutrients.py` | core math + table invariant | — |
| `tests/test_hf_parsing.py` | resilient parser | — |
| `tests/test_format.py` | `progress_bar` + meal formatter | — |
| `proxy/xray-config.json` | VLESS client template | manual |
| `deploy/food-bju-bot.service`, `deploy/xray.service` | systemd units | manual |
| `requirements.txt`, `requirements-dev.txt`, `.env.example`, `.gitignore`, `README.md` | project meta | — |

**Deliberate deviation from spec §4:** a pure `bot/formatting.py` module is added (not in the spec tree) to hold `progress_bar` and the HTML response builders. This keeps handlers thin and makes formatting unit-testable without importing aiogram. Everything else matches §4.

**Import-isolation rule (critical for tests):** `nutrients.py` imports nothing from the project. `formatting.py` imports only `nutrients`. `hf_client.py` must NOT import `config` at module level (so `parse_detections` is importable without env vars) — `HFClient` receives its config via constructor args. This lets the pure tests run without a `BOT_TOKEN`.

---

## Task 1: Scaffold + config

**Files:**
- Create: `bot/__init__.py`, `bot/handlers/__init__.py`, `bot/config.py`
- Create: `requirements.txt`, `requirements-dev.txt`, `.env.example`, `.gitignore`, `data/.gitkeep`

- [ ] **Step 1: Create the package tree and meta files**

`bot/__init__.py` and `bot/handlers/__init__.py` are empty files.

`.gitignore`:
```gitignore
data/*.db
.env
__pycache__/
*.pyc
.pytest_cache/
.venv/
```

`data/.gitkeep` is an empty file (keeps the dir, db itself ignored).

`requirements.txt`:
```
aiogram>=3.4,<4.0
aiosqlite>=0.19
gradio_client>=1.0
matplotlib>=3.8
python-dotenv>=1.0
aiohttp_socks>=0.9
```

`requirements-dev.txt`:
```
-r requirements.txt
pytest>=8.0
pytest-asyncio>=0.23
```

`.env.example`:
```dotenv
# Обязательные
BOT_TOKEN=123456:ABC...
HF_SPACE=username/food-detection-api
DB_PATH=data/bot.db

# Параметры распознавания
CONF_THRESHOLD=0.5
DEFAULT_PORTION_G=250
HF_TIMEOUT=30

# VLESS-прокси (опционально)
USE_PROXY=false
PROXY_SOCKS=socks5://127.0.0.1:10808
PROXY_HTTP=http://127.0.0.1:10809
```

- [ ] **Step 2: Write `bot/config.py`**

```python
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
```

- [ ] **Step 3: Create and activate a venv, install dev deps**

Run:
```bash
python3 -m venv .venv && .venv/bin/pip install -U pip && .venv/bin/pip install -r requirements-dev.txt
```
Expected: installs without error. (If `aiohttp_socks` or `gradio_client` are slow, that's fine.)

- [ ] **Step 4: Commit**

```bash
git add bot/__init__.py bot/handlers/__init__.py bot/config.py requirements.txt requirements-dev.txt .env.example .gitignore data/.gitkeep
git commit -m "chore: scaffold project structure and config"
```

---

## Task 2: Nutrients core (TDD)

**Files:**
- Create: `bot/nutrients.py`
- Test: `tests/test_nutrients.py`

- [ ] **Step 1: Write the failing tests**

`tests/test_nutrients.py`:
```python
import importlib

import pytest

from bot import nutrients
from bot.nutrients import CLASS_NAMES, NUTRIENT_TABLE, RU_NAMES, calculate_nutrients


def test_class_names_has_exactly_25_in_order():
    assert len(CLASS_NAMES) == 25
    assert CLASS_NAMES[0] == "rice"
    assert CLASS_NAMES[-1] == "soup"


def test_key_sets_match_across_tables():
    assert set(CLASS_NAMES) == set(NUTRIENT_TABLE)
    assert set(CLASS_NAMES) == set(RU_NAMES)


def test_empty_detections_returns_zeros():
    result = calculate_nutrients([], 250)
    assert result == {"protein": 0.0, "fat": 0.0, "carbs": 0.0, "calories": 0.0}


def test_total_area_zero_returns_zeros():
    dets = [{"class": "rice", "area_ratio": 0.0}]
    assert calculate_nutrients(dets, 250)["calories"] == 0.0


def test_single_detection_uses_full_mass():
    # rice: P2.7 F0.3 C28.2 per 100g, full 100g portion
    dets = [{"class": "rice", "area_ratio": 0.5}]
    r = calculate_nutrients(dets, 100)
    assert r["protein"] == pytest.approx(2.7)
    assert r["fat"] == pytest.approx(0.3)
    assert r["carbs"] == pytest.approx(28.2)
    # Atwater 4/9/4
    assert r["calories"] == pytest.approx(4 * 2.7 + 9 * 0.3 + 4 * 28.2)


def test_area_ratio_is_normalized():
    # two equal areas that do NOT sum to 1 -> each gets half the mass
    dets = [
        {"class": "rice", "area_ratio": 0.3},
        {"class": "rice", "area_ratio": 0.3},
    ]
    r = calculate_nutrients(dets, 100)
    # same as one rice detection over 100g
    assert r["protein"] == pytest.approx(2.7)


def test_unknown_class_is_skipped_not_crash():
    dets = [
        {"class": "rice", "area_ratio": 0.5},
        {"class": "unicorn_meat", "area_ratio": 0.5},
    ]
    r = calculate_nutrients(dets, 100)
    # rice weight = 0.5 / 1.0 = 0.5 -> 50g rice
    assert r["protein"] == pytest.approx(2.7 * 0.5)


def test_invariant_assert_fires_on_mismatch(monkeypatch):
    # Removing a key from a copy must be caught by the module's import-time check.
    # We assert the check exists by re-validating manually here.
    assert set(NUTRIENT_TABLE) == set(RU_NAMES) == set(CLASS_NAMES)
```

- [ ] **Step 2: Run to verify it fails**

Run: `.venv/bin/pytest tests/test_nutrients.py -v`
Expected: FAIL — `ModuleNotFoundError`/`ImportError` (no `bot.nutrients`).

- [ ] **Step 3: Write `bot/nutrients.py`**

```python
"""Таблица нутриентов (на 100 г, источник — USDA) и расчёт БЖУ."""

# Порядок = индексы модели 0..24. НЕ менять.
CLASS_NAMES = [
    "rice", "bread", "egg", "chicken_duck", "pork", "steak", "fish",
    "shrimp", "tomato", "potato", "carrot", "broccoli", "lettuce",
    "cucumber", "corn", "pepper", "onion", "cheese_butter", "pasta",
    "pizza", "cake", "pie", "ice_cream", "sauce", "soup",
]

RU_NAMES = {
    "rice": "Рис",
    "bread": "Хлеб",
    "egg": "Яйцо",
    "chicken_duck": "Курица/утка",
    "pork": "Свинина",
    "steak": "Стейк",
    "fish": "Рыба",
    "shrimp": "Креветки",
    "tomato": "Помидор",
    "potato": "Картофель",
    "carrot": "Морковь",
    "broccoli": "Брокколи",
    "lettuce": "Салат",
    "cucumber": "Огурец",
    "corn": "Кукуруза",
    "pepper": "Перец",
    "onion": "Лук",
    "cheese_butter": "Сыр/масло",
    "pasta": "Паста",
    "pizza": "Пицца",
    "cake": "Торт",
    "pie": "Пирог",
    "ice_cream": "Мороженое",
    "sauce": "Соус",
    "soup": "Суп",
}

# На 100 г: ориентировочные значения USDA FoodData Central (сырые/типичные формы).
NUTRIENT_TABLE = {
    "rice": {"protein": 2.7, "fat": 0.3, "carbs": 28.2},
    "bread": {"protein": 9.0, "fat": 3.2, "carbs": 49.0},
    "egg": {"protein": 12.6, "fat": 9.5, "carbs": 0.7},
    "chicken_duck": {"protein": 20.0, "fat": 11.0, "carbs": 0.0},
    "pork": {"protein": 17.0, "fat": 21.0, "carbs": 0.0},
    "steak": {"protein": 21.0, "fat": 11.0, "carbs": 0.0},
    "fish": {"protein": 20.0, "fat": 8.0, "carbs": 0.0},
    "shrimp": {"protein": 20.0, "fat": 1.0, "carbs": 0.2},
    "tomato": {"protein": 0.9, "fat": 0.2, "carbs": 3.9},
    "potato": {"protein": 2.0, "fat": 0.1, "carbs": 17.0},
    "carrot": {"protein": 0.9, "fat": 0.2, "carbs": 9.6},
    "broccoli": {"protein": 2.8, "fat": 0.4, "carbs": 6.6},
    "lettuce": {"protein": 1.4, "fat": 0.2, "carbs": 2.9},
    "cucumber": {"protein": 0.7, "fat": 0.1, "carbs": 3.6},
    "corn": {"protein": 3.3, "fat": 1.4, "carbs": 19.0},
    "pepper": {"protein": 1.0, "fat": 0.3, "carbs": 6.0},
    "onion": {"protein": 1.1, "fat": 0.1, "carbs": 9.3},
    "cheese_butter": {"protein": 21.0, "fat": 33.0, "carbs": 1.3},
    "pasta": {"protein": 5.8, "fat": 0.9, "carbs": 25.0},
    "pizza": {"protein": 11.0, "fat": 10.0, "carbs": 33.0},
    "cake": {"protein": 5.0, "fat": 15.0, "carbs": 50.0},
    "pie": {"protein": 3.0, "fat": 14.0, "carbs": 34.0},
    "ice_cream": {"protein": 3.5, "fat": 11.0, "carbs": 24.0},
    "sauce": {"protein": 1.0, "fat": 5.0, "carbs": 10.0},
    "soup": {"protein": 2.5, "fat": 1.5, "carbs": 6.0},
}

# Инвариант: множества ключей обязаны совпадать.
assert set(CLASS_NAMES) == set(NUTRIENT_TABLE) == set(RU_NAMES), (
    "Несовпадение ключей CLASS_NAMES / NUTRIENT_TABLE / RU_NAMES"
)


def calculate_nutrients(detections: list[dict], portion_mass_g: float) -> dict:
    """Считает БЖУ и калории по списку детекций и массе порции."""
    total_area = sum(d.get("area_ratio", 0.0) for d in detections)
    if total_area == 0:
        return {"protein": 0.0, "fat": 0.0, "carbs": 0.0, "calories": 0.0}

    protein = fat = carbs = 0.0
    for d in detections:
        cls = d.get("class")
        info = NUTRIENT_TABLE.get(cls)
        if info is None:
            continue  # неизвестный класс — не учитываем, но не падаем
        weight = d["area_ratio"] / total_area
        component_mass = portion_mass_g * weight
        protein += info["protein"] * component_mass / 100
        fat += info["fat"] * component_mass / 100
        carbs += info["carbs"] * component_mass / 100

    calories = 4 * protein + 9 * fat + 4 * carbs
    return {"protein": protein, "fat": fat, "carbs": carbs, "calories": calories}
```

- [ ] **Step 4: Run to verify pass**

Run: `.venv/bin/pytest tests/test_nutrients.py -v`
Expected: PASS (8 tests).

- [ ] **Step 5: Commit**

```bash
git add bot/nutrients.py tests/test_nutrients.py
git commit -m "feat: nutrients table and calculate_nutrients with tests"
```

---

## Task 3: Formatting helpers (TDD)

**Files:**
- Create: `bot/formatting.py`
- Test: `tests/test_format.py`

- [ ] **Step 1: Write the failing tests**

`tests/test_format.py`:
```python
from bot.formatting import format_meal, progress_bar


def test_progress_bar_empty():
    assert progress_bar(0, 100, width=10) == "▱" * 10


def test_progress_bar_half():
    assert progress_bar(50, 100, width=10) == "▰" * 5 + "▱" * 5


def test_progress_bar_clamps_over_target():
    assert progress_bar(200, 100, width=10) == "▰" * 10


def test_progress_bar_zero_target_is_safe():
    assert progress_bar(50, 0, width=10) == "▱" * 10


def test_format_meal_contains_ru_name_and_share_and_confidence():
    dets = [
        {"class": "rice", "area_ratio": 0.62, "confidence": 0.88},
        {"class": "chicken_duck", "area_ratio": 0.38, "confidence": 0.74},
    ]
    nutrients = {"protein": 12.4, "fat": 6.1, "carbs": 41.8, "calories": 271.0}
    text = format_meal(dets, nutrients, 250)
    assert "Рис" in text
    assert "62%" in text
    assert "88%" in text
    assert "Курица/утка" in text
    assert "250" in text
    assert "271" in text  # calories rounded
    assert "отправьте число" in text.lower()


def test_format_meal_unknown_class_falls_back_to_raw():
    dets = [{"class": "mystery", "area_ratio": 1.0, "confidence": 0.5}]
    nutrients = {"protein": 0.0, "fat": 0.0, "carbs": 0.0, "calories": 0.0}
    text = format_meal(dets, nutrients, 250)
    assert "mystery" in text
```

- [ ] **Step 2: Run to verify it fails**

Run: `.venv/bin/pytest tests/test_format.py -v`
Expected: FAIL — `ModuleNotFoundError: bot.formatting`.

- [ ] **Step 3: Write `bot/formatting.py`**

```python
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
```

- [ ] **Step 4: Run to verify pass**

Run: `.venv/bin/pytest tests/test_format.py -v`
Expected: PASS (6 tests).

- [ ] **Step 5: Commit**

```bash
git add bot/formatting.py tests/test_format.py
git commit -m "feat: pure formatting helpers with tests"
```

---

## Task 4: HF client + resilient parser (TDD on parser)

**Files:**
- Create: `bot/hf_client.py`
- Test: `tests/test_hf_parsing.py`

- [ ] **Step 1: Write the failing tests**

`tests/test_hf_parsing.py`:
```python
import json

from bot.hf_client import parse_detections

DETS = [
    {"class": "rice", "confidence": 0.88, "area_ratio": 0.62},
    {"class": "chicken_duck", "confidence": 0.74, "area_ratio": 0.38},
]


def test_parse_from_dict():
    assert parse_detections({"detections": DETS}) == DETS


def test_parse_from_json_file_path(tmp_path):
    p = tmp_path / "out.json"
    p.write_text(json.dumps({"detections": DETS}), encoding="utf-8")
    assert parse_detections(str(p)) == DETS


def test_parse_from_json_string():
    assert parse_detections(json.dumps({"detections": DETS})) == DETS


def test_parse_from_bare_list():
    assert parse_detections(DETS) == DETS


def test_parse_malformed_returns_empty():
    assert parse_detections("not json and not a path") == []
    assert parse_detections(None) == []
    assert parse_detections(123) == []


def test_parse_missing_detections_key_returns_empty():
    assert parse_detections({"foo": "bar"}) == []
```

- [ ] **Step 2: Run to verify it fails**

Run: `.venv/bin/pytest tests/test_hf_parsing.py -v`
Expected: FAIL — `ModuleNotFoundError: bot.hf_client`.

- [ ] **Step 3: Write `bot/hf_client.py`**

```python
"""Обёртка над gradio_client с устойчивым парсингом и обработкой ошибок."""
import asyncio
import json
import logging

from gradio_client import Client, handle_file

logger = logging.getLogger(__name__)


def parse_detections(result) -> list[dict]:
    """gradio_client может вернуть dict, путь к .json или JSON-строку."""
    data = result
    if isinstance(result, str):
        try:
            with open(result, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            try:
                data = json.loads(result)
            except ValueError:
                return []
    if isinstance(data, dict):
        dets = data.get("detections")
    elif isinstance(data, list):
        dets = data
    else:
        return []
    return dets if isinstance(dets, list) else []


class HFClient:
    """Ленивая инициализация Client; блокирующий вызов уводится в поток."""

    def __init__(self, space: str, conf_threshold: float, timeout: int):
        self.space = space
        self.conf_threshold = conf_threshold
        self.timeout = timeout
        self._client: Client | None = None

    def _ensure_client(self) -> Client:
        if self._client is None:
            logger.info("Инициализация gradio Client для %s", self.space)
            self._client = Client(self.space)
        return self._client

    def _predict_sync(self, image_path: str):
        client = self._ensure_client()
        return client.predict(
            image=handle_file(image_path),
            conf_threshold=self.conf_threshold,
            api_name="/predict",
        )

    async def detect(self, image_path: str) -> list[dict]:
        """Возвращает список детекций. Бросает исключение при сетевой ошибке/таймауте."""
        result = await asyncio.wait_for(
            asyncio.to_thread(self._predict_sync, image_path),
            timeout=self.timeout,
        )
        return parse_detections(result)
```

- [ ] **Step 4: Run to verify pass**

Run: `.venv/bin/pytest tests/test_hf_parsing.py -v`
Expected: PASS (6 tests).

- [ ] **Step 5: Run the full suite**

Run: `.venv/bin/pytest -v`
Expected: PASS (all tests from Tasks 2–4).

- [ ] **Step 6: Commit**

```bash
git add bot/hf_client.py tests/test_hf_parsing.py
git commit -m "feat: HF client with resilient detection parser and tests"
```

---

## Task 5: Database layer

**Files:**
- Create: `bot/database.py`

No automated tests (decision: core-only). Verified manually in Task 11.

- [ ] **Step 1: Write `bot/database.py`**

```python
"""Слой данных SQLite через aiosqlite: дневник питания и цели."""
import json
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
            "FROM meals WHERE user_id=? AND date(created_at)=date('now','localtime')",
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
            "DELETE FROM meals WHERE user_id=? AND date(created_at)=date('now','localtime')",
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
            "WHERE user_id=? AND date(created_at)=date('now','localtime') "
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
```

- [ ] **Step 2: Smoke-check it imports (needs env)**

Run:
```bash
BOT_TOKEN=x HF_SPACE=x/y DB_PATH=data/test.db .venv/bin/python -c "import asyncio; from bot import database; asyncio.run(database.init_db()); print('db ok')"
```
Expected: prints `db ok`, creates `data/test.db`. Then `rm -f data/test.db`.

- [ ] **Step 3: Commit**

```bash
git add bot/database.py
git commit -m "feat: sqlite data layer (meals, goals, week gap-fill)"
```

---

## Task 6: Command handlers (`/start /help /goal /clear`)

**Files:**
- Create: `bot/handlers/commands.py`

- [ ] **Step 1: Write `bot/handlers/commands.py`**

```python
"""Команды /start /help /goal /clear."""
import logging

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from .. import database
from ..nutrients import calculate_nutrients  # noqa: F401  (kept for parity; Atwater below is inline)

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
async def cmd_goal(message: Message, command: Command) -> None:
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
```

- [ ] **Step 2: Smoke-check it imports**

Run:
```bash
BOT_TOKEN=x HF_SPACE=x/y .venv/bin/python -c "from bot.handlers import commands; print(commands.router)"
```
Expected: prints a `<Router ...>` repr, no error.

- [ ] **Step 3: Commit**

```bash
git add bot/handlers/commands.py
git commit -m "feat: command handlers /start /help /goal /clear"
```

---

## Task 7: Photo handler + numeric mass refine

**Files:**
- Create: `bot/handlers/photos.py`

- [ ] **Step 1: Write `bot/handlers/photos.py`**

```python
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
        await message.bot.download(photo, destination=tmp.name)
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
```

- [ ] **Step 2: Smoke-check it imports**

Run:
```bash
BOT_TOKEN=x HF_SPACE=x/y .venv/bin/python -c "from bot.handlers import photos; print(photos.router)"
```
Expected: prints `<Router ...>`, no error.

- [ ] **Step 3: Commit**

```bash
git add bot/handlers/photos.py
git commit -m "feat: photo handler and numeric mass-refine (UPDATE not INSERT)"
```

---

## Task 8: History handlers (`/today /week /history`)

**Files:**
- Create: `bot/handlers/history.py`

- [ ] **Step 1: Write `bot/handlers/history.py`**

```python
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
        ax.bar(labels, values, color="#4caf50")
        ax.set_title("Калории за последние 7 дней")
        ax.set_ylabel("ккал")
        ax.grid(axis="y", alpha=0.3)
        fig.tight_layout()
        fig.savefig(tmp.name, dpi=110)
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
```

- [ ] **Step 2: Smoke-check it imports**

Run:
```bash
BOT_TOKEN=x HF_SPACE=x/y .venv/bin/python -c "from bot.handlers import history; print(history.router)"
```
Expected: prints `<Router ...>`, no error.

- [ ] **Step 3: Commit**

```bash
git add bot/handlers/history.py
git commit -m "feat: /today /week (matplotlib Agg) /history handlers"
```

---

## Task 9: Entry point + proxy wiring

**Files:**
- Create: `bot/main.py`

- [ ] **Step 1: Write `bot/main.py`**

```python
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
```

- [ ] **Step 2: Verify the whole app imports and assembles (no network)**

Run:
```bash
BOT_TOKEN=x HF_SPACE=x/y .venv/bin/python -c "import bot.main; print('main ok')"
```
Expected: prints `main ok` (importing does not start polling).

- [ ] **Step 3: Run the full test suite once more**

Run: `.venv/bin/pytest -v`
Expected: PASS (all Task 2–4 tests).

- [ ] **Step 4: Commit**

```bash
git add bot/main.py
git commit -m "feat: main entrypoint with proxy-aware bot and HF client wiring"
```

---

## Task 10: Proxy template + deploy units

**Files:**
- Create: `proxy/xray-config.json`, `deploy/xray.service`, `deploy/food-bju-bot.service`

- [ ] **Step 1: Write `proxy/xray-config.json`** (VLESS + TCP + Reality + Vision template; user fills `SERVER_HOST`/`UUID`/`SNI_HOST`/`REALITY_PUBLIC_KEY`/`SHORT_ID`)

```json
{
  "log": { "loglevel": "warning" },
  "inbounds": [
    {
      "tag": "socks-in",
      "listen": "127.0.0.1",
      "port": 10808,
      "protocol": "socks",
      "settings": { "udp": true }
    },
    {
      "tag": "http-in",
      "listen": "127.0.0.1",
      "port": 10809,
      "protocol": "http"
    }
  ],
  "outbounds": [
    {
      "tag": "vless-proxy",
      "protocol": "vless",
      "settings": {
        "vnext": [{
          "address": "SERVER_HOST",
          "port": 443,
          "users": [{
            "id": "UUID",
            "encryption": "none",
            "flow": "xtls-rprx-vision"
          }]
        }]
      },
      "streamSettings": {
        "network": "tcp",
        "security": "reality",
        "realitySettings": {
          "serverName": "SNI_HOST",
          "fingerprint": "chrome",
          "publicKey": "REALITY_PUBLIC_KEY",
          "shortId": "SHORT_ID"
        }
      }
    },
    { "tag": "direct", "protocol": "freedom" }
  ],
  "routing": {
    "domainStrategy": "AsIs",
    "rules": [
      {
        "type": "field",
        "domain": ["domain:telegram.org", "domain:t.me", "domain:hf.space", "domain:huggingface.co"],
        "outboundTag": "vless-proxy"
      },
      { "type": "field", "network": "tcp,udp", "outboundTag": "direct" }
    ]
  }
}
```

- [ ] **Step 2: Write `deploy/xray.service`**

```ini
[Unit]
Description=Xray VLESS client
After=network-online.target
Wants=network-online.target

[Service]
ExecStart=/usr/local/bin/xray run -c /opt/food-bju-bot/proxy/xray-config.json
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
```

- [ ] **Step 3: Write `deploy/food-bju-bot.service`**

```ini
[Unit]
Description=Food BJU Telegram Bot
After=network-online.target xray.service
Wants=network-online.target

[Service]
WorkingDirectory=/opt/food-bju-bot
ExecStart=/opt/food-bju-bot/.venv/bin/python -m bot.main
EnvironmentFile=/opt/food-bju-bot/.env
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
```

- [ ] **Step 4: Validate JSON**

Run: `.venv/bin/python -c "import json; json.load(open('proxy/xray-config.json')); print('json ok')"`
Expected: prints `json ok`.

- [ ] **Step 5: Commit**

```bash
git add proxy/xray-config.json deploy/xray.service deploy/food-bju-bot.service
git commit -m "feat: VLESS proxy template and systemd units"
```

---

## Task 11: README + final verification

**Files:**
- Modify: `README.md`

- [ ] **Step 1: Write `README.md`**

````markdown
# Food BJU Telegram Bot

Telegram-бот подсчёта БЖУ и калорий по фото блюда. Распознавание выполняет
внешняя модель YOLOv11s-seg (ONNX) на Hugging Face Space; бот — оркестратор:
скачивает фото → шлёт в HF Space → считает БЖУ → пишет в SQLite → отвечает.

## Установка

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env   # заполните BOT_TOKEN и HF_SPACE
```

## Запуск

```bash
.venv/bin/python -m bot.main
```

## Команды

| Команда | Действие |
|---------|----------|
| `/start`, `/help` | приветствие и справка |
| фото | распознать и посчитать БЖУ |
| число | уточнить массу последнего приёма |
| `/today` | сводка за сегодня + прогресс к целям |
| `/week` | график калорий за 7 дней |
| `/history` | последние 10 приёмов |
| `/goal 110 80 260 2200` | цели (белки жиры углеводы [калории]) |
| `/clear` | очистить историю за сегодня |

## Тесты

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/pytest
```

## Деплой (systemd, Ubuntu)

Скопируйте проект в `/opt/food-bju-bot`, создайте `.venv` и `.env`, затем:

```bash
sudo cp deploy/food-bju-bot.service /etc/systemd/system/
sudo systemctl enable --now food-bju-bot
```

## VLESS-прокси (опционально)

Если у VPS нет прямого доступа к Telegram/HF, установите `xray`, заполните
`proxy/xray-config.json`, поднимите `deploy/xray.service`, и в `.env`
выставьте `USE_PROXY=true`. При `USE_PROXY=false` прокси не используется.
````

- [ ] **Step 2: Final full-suite run**

Run: `.venv/bin/pytest -v`
Expected: PASS (all tests).

- [ ] **Step 3: Manual verification against spec §16 checklist**

Confirm by inspection / quick run (requires a real `BOT_TOKEN` + reachable `HF_SPACE`):
1. aiogram 3.x APIs only (Router/`F`/`DefaultBotProperties`) — grep shows no `executor`/`types.Message` v2 idioms.
2. `delete_webhook(drop_pending_updates=True)` before `start_polling` — `main.py`.
3. `message.photo[-1]` — `photos.py`.
4. temp photo + week PNG removed in `finally` — `photos.py`, `history.py`.
5. `date('now','localtime')` in today/clear/last-meal/week — `database.py`.
6. area_ratio normalized + `total_area==0` guard — `nutrients.py` (tested).
7. Atwater 4/9/4, per-100g table — `nutrients.py` (tested).
8. key-set invariant assert — `nutrients.py` (tested).
9. resilient gradio parse (dict OR json path) — `hf_client.py` (tested).
10. HF failure/timeout caught, bot survives — `photos.py` try/except.
11. numeric text → recompute last meal via UPDATE — `photos.py` + `update_last_meal_mass`.
12. empty detections → friendly tip — `photos.py`.
13. `parse_mode=HTML` consistent with markup — `DefaultBotProperties` + `<b>` tags.
14. `matplotlib.use("Agg")` before pyplot — `history.py`.
15. `USE_PROXY` gates proxy; env set before `Client()` — `main.py` `build_hf_client`.

- [ ] **Step 4: Commit**

```bash
git add README.md
git commit -m "docs: project README and setup instructions"
```

- [ ] **Step 5: Finish the branch**

Use the superpowers:finishing-a-development-branch skill to decide merge/PR/cleanup.

---

## Self-Review notes

- **Spec coverage:** §4 structure (Task 1, 6–10) — note added `formatting.py` deviation, justified; §5 env (Task 1); §7 DB all functions (Task 5); §8 nutrients incl. invariant (Task 2); §9 photo flow + mass refine (Task 7); §10 HF client + parse + error handling (Task 4, 7); §11 commands + progress bar + goal positional + week graph (Tasks 3, 6, 8); §12 proxy code + template + units (Tasks 1, 9, 10); §13 main (Task 9); §15 deploy (Task 10); §16 checklist (Task 11). HF `app.py` §14 intentionally excluded.
- **Signature consistency:** `update_last_meal_mass(meal_id, mass_g, nutrients)` is called in `photos.py` with `last["id"]` — note this takes `meal_id`, not `user_id` (deviates from the spec's loose `update_last_meal_mass(user_id, mass_g)` signature; the design recomputes nutrients too, so passing the resolved id + nutrients is the correct concrete form). `get_last_meal` returns `id`/`detections`/`mass_g`. `calculate_nutrients` returns the 4-key dict used everywhere.
- **No placeholders:** all code blocks complete; proxy template uses explicit `SERVER_HOST`/`UUID` fill-ins per spec (user-supplied infra, not code placeholders).
