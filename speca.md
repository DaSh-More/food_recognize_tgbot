# Спецификация Telegram-бота «Подсчёт БЖУ по фото блюда»

Документ предназначен для передачи в Claude Code как техническое задание на
реализацию. Здесь зафиксированы все ключевые моменты, без которых система
работает неверно. Реализуй строго по этой спецификации; при отклонениях
явно фиксируй причину.

---

## 1. Назначение и контекст

Бот — пользовательский интерфейс к нейросетевой системе детекции и
классификации пищевых продуктов. Пользователь отправляет фотографию блюда,
бот распознаёт продукты, рассчитывает белки/жиры/углеводы (БЖУ) и калорийность,
сохраняет приём пищи в дневник и показывает дневную/недельную сводку.

Распознавание выполняет **внешняя модель** (YOLOv11s-seg в формате ONNX),
развёрнутая отдельно как Gradio-приложение на Hugging Face Spaces. Бот **не**
содержит модели и не делает инференс локально — он лишь оркестратор:
скачивает фото → шлёт в HF Space → получает JSON детекций → считает БЖУ по
локальной таблице → пишет в БД → отвечает пользователю.

---

## 2. Архитектура

Четыре узла, три слоя кода в репозитории бота:

```
[Клиент Telegram] → [Серверы Telegram] → [Бэкенд бота (aiogram)] → [HF Space (Gradio/ONNX)]
                                                │
                                                └── [SQLite (aiosqlite)]
```

- **Слой 1 (внешний, НЕ в этом репозитории):** YOLOv11s-seg ONNX на HF Space,
  отдаёт JSON `{"detections": [...]}`. Описание app.py — раздел 14, для справки.
- **Слой 2 (этот репозиторий):** бот на aiogram 3.x — приём сообщений, расчёт
  БЖУ, форматирование ответов.
- **Слой 3:** локальная БД SQLite через `aiosqlite` — дневник питания и цели.

Опционально (раздел 12): весь исходящий трафик бота (к Telegram и/или к HF
Space) может маршрутизироваться через **VLESS-прокси**.

---

## 3. Технологический стек и версии (КРИТИЧНО)

- Python 3.11+
- **aiogram == 3.x** (НЕ 2.x — API кардинально другой: Router, magic-filters `F`,
  `DefaultBotProperties`). Любой код в стиле 2.x неприемлем.
- `aiosqlite` — асинхронный доступ к SQLite.
- `gradio_client` — клиент к HF Space.
- `matplotlib` — график недельного потребления (рендер в файл, без GUI-бэкенда:
  `matplotlib.use("Agg")`).
- `aiohttp_socks` — нужен **только** если включён VLESS-прокси через SOCKS5.

Связь с Telegram — **long polling** (`dp.start_polling`). Вебхуки не требуются
для MVP.

---

## 4. Структура проекта

```
food-bju-bot/
├── bot/
│   ├── __init__.py
│   ├── main.py            # точка входа, сборка Dispatcher, запуск polling
│   ├── config.py          # чтение env, конфигурация
│   ├── database.py        # init_db, save_meal, get_today_summary, get_week, get_history, clear_today, get/set_goals
│   ├── nutrients.py       # NUTRIENT_TABLE, RU_NAMES, CLASS_NAMES, calculate_nutrients
│   ├── hf_client.py       # обёртка над gradio_client + обработка ошибок
│   └── handlers/
│       ├── __init__.py
│       ├── commands.py    # /start /help /goal /clear
│       ├── photos.py      # приём фото + уточнение массы числом
│       └── history.py     # /today /week /history
├── data/                  # bot.db создаётся здесь (gitignore)
├── proxy/                 # опционально: конфиг Xray для VLESS (раздел 12)
│   └── xray-config.json
├── deploy/
│   ├── food-bju-bot.service
│   └── xray.service       # опционально
├── .env.example
├── requirements.txt
└── README.md
```

---

## 5. Переменные окружения (`.env`)

```dotenv
# Обязательные
BOT_TOKEN=123456:ABC...                 # токен от @BotFather
HF_SPACE=username/food-detection-api    # id Space с моделью
DB_PATH=data/bot.db

# Параметры распознавания
CONF_THRESHOLD=0.5                       # порог уверенности, передаётся в HF Space
DEFAULT_PORTION_G=250                    # масса порции по умолчанию, г
HF_TIMEOUT=30                            # таймаут запроса к HF Space, сек

# VLESS-прокси (опционально, раздел 12)
USE_PROXY=false                          # true → весь трафик бота через локальный прокси
PROXY_SOCKS=socks5://127.0.0.1:10808     # для aiogram (нужен aiohttp_socks)
PROXY_HTTP=http://127.0.0.1:10809        # для gradio_client (через env HTTP(S)_PROXY)
```

`config.py` читает всё это, приводит типы (`DEFAULT_PORTION_G` → int,
`CONF_THRESHOLD` → float, `USE_PROXY` → bool) и валидирует наличие
обязательных значений (падать с понятной ошибкой, если `BOT_TOKEN` пуст).

---

## 6. Зависимости (`requirements.txt`)

```
aiogram>=3.4,<4.0
aiosqlite>=0.19
gradio_client>=1.0
matplotlib>=3.8
python-dotenv>=1.0
aiohttp_socks>=0.9      # нужен только при USE_PROXY=true с SOCKS5
```

---

## 7. Слой данных — `database.py`

### Схема (создавать в `init_db`, идемпотентно)

```sql
CREATE TABLE IF NOT EXISTS meals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    detections TEXT,           -- JSON-строка списка детекций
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
```

### Функции (все `async`)

- `init_db()` — создать таблицы и индекс. Вызывается один раз при старте,
  до запуска polling.
- `save_meal(user_id, detections: list, nutrients: dict, mass_g: float)` —
  `detections` сериализуется `json.dumps(..., ensure_ascii=False)`.
  Должна возвращать `id` вставленной строки (нужно для «последнего приёма»,
  см. уточнение массы в разделе 9).
- `get_today_summary(user_id) -> dict` — суммы за сегодня. **КРИТИЧНО:**
  фильтр по дате `date(created_at) = date('now', 'localtime')` (без `localtime`
  будет UTC и сводка «съедет» относительно местного дня). Возвращает
  `{protein, fat, carbs, calories, meals_count}`, `None`-суммы → `0.0`.
- `get_week(user_id) -> list[(date_str, calories)]` — суммы калорий по дням за
  последние 7 дней для графика. Дни без записей должны присутствовать с 0
  (заполнять отсутствующие даты на стороне Python, чтобы график был непрерывным).
- `get_history(user_id, limit=10) -> list[dict]` — последние N приёмов
  (created_at, detections, mass_g, calories, protein, fat, carbs).
- `clear_today(user_id)` — удалить записи meals за текущий локальный день.
- `get_goals(user_id) -> dict` — вернуть цели; если строки нет — дефолты
  (2000/100/70/250). `set_goals(user_id, ...)` — UPSERT (`INSERT ... ON CONFLICT(user_id) DO UPDATE`).
- `update_last_meal_mass(user_id, mass_g)` / `get_last_meal(user_id)` —
  для пересчёта массы (раздел 9).

---

## 8. Таблица нутриентов и расчёт — `nutrients.py`

### Список классов (РОВНО 25, порядок = индексы модели 0..24, НЕ менять)

```python
CLASS_NAMES = [
    "rice", "bread", "egg", "chicken_duck", "pork", "steak", "fish",
    "shrimp", "tomato", "potato", "carrot", "broccoli", "lettuce",
    "cucumber", "corn", "pepper", "onion", "cheese_butter", "pasta",
    "pizza", "cake", "pie", "ice_cream", "sauce", "soup",
]
```

### `RU_NAMES: dict[str, str]`

Русские отображаемые названия для каждого класса (рис → «Рис», bread → «Хлеб»,
chicken_duck → «Курица/утка», cheese_butter → «Сыр/масло» и т.д.). Используется
только в ответах пользователю; ключи БД и модели остаются английскими.

### `NUTRIENT_TABLE: dict[str, dict]`

На **100 г** продукта, источник — USDA FoodData Central, для сырых/типичных
форм. Структура:

```python
NUTRIENT_TABLE = {
    "rice": {"protein": 2.7, "fat": 0.3, "carbs": 28.2},
    # ... ровно 25 ключей, совпадающих с CLASS_NAMES
}
```

Значения заполни корректными ориентировочными числами из USDA на 100 г.
**Инвариант:** множества ключей `NUTRIENT_TABLE`, `RU_NAMES` и `CLASS_NAMES`
обязаны совпадать; добавь автопроверку при импорте модуля (assert), иначе
KeyError всплывёт в рантайме при редком классе.

### `calculate_nutrients(detections, portion_mass_g) -> dict` (КРИТИЧНО)

Алгоритм фиксирован:

1. `total_area = sum(d["area_ratio"] for d in detections)`.
2. Если `total_area == 0` → вернуть нули (защита от деления на ноль).
3. Для каждой детекции:
   - `weight = d["area_ratio"] / total_area` (нормировка долей: суммы масок
     могут не давать 1 из-за перекрытий — нормировать ОБЯЗАТЕЛЬНО);
   - `component_mass = portion_mass_g * weight`;
   - `protein/fat/carbs += NUTRIENT_TABLE[cls][k] * component_mass / 100`.
4. Калорийность по формуле **Атуотера**: `calories = 4*protein + 9*fat + 4*carbs`
   (коэффициенты 4/9/4 — не менять).

Возврат: `{"protein", "fat", "carbs", "calories"}` (float).

---

## 9. Обработка фото — `handlers/photos.py` (ядро бота)

### Приём фотографии (`F.photo`)

1. Сразу ответить «⏳ Распознаю продукты на фото…».
2. Взять **максимальное** разрешение: `photo = message.photo[-1]`.
3. Скачать во временный файл (`tempfile.NamedTemporaryFile(suffix=".jpg")`),
   `await message.bot.download(photo, destination=tmp.name)`.
4. Отправить в HF Space через `hf_client` (раздел 10), `conf_threshold` из конфига.
5. Распарсить `detections`. **Если список пуст** → дружелюбное сообщение:
   «Не удалось распознать продукты. Сними при лучшем освещении и сверху, без
   перекрытий» (рекомендации обоснованы тестами модели: просадка на низком
   освещении и перекрытиях).
6. Иначе: `nutrients = calculate_nutrients(detections, DEFAULT_PORTION_G)`,
   отформатировать ответ, сохранить приём (`save_meal`), запомнить **id/контекст
   последнего приёма** пользователя для последующего уточнения массы.
7. Временный файл удалить в `finally` (`os.unlink`) при любом исходе.

### Уточнение массы порции числом (КРИТИЧНО, легко упустить)

После ответа бот подсказывает: «Чтобы уточнить массу порции, отправьте число
в граммах». Нужен **отдельный хендлер на текстовое сообщение — число**
(`F.text.regexp(...)` или проверка `text.isdigit()`):

- берёт **последний** приём пользователя за сегодня (`get_last_meal`),
- пересчитывает БЖУ под новую массу (детекции уже сохранены как JSON — взять их
  оттуда, прогнать `calculate_nutrients` с новой массой),
- обновляет строку в БД (`update_last_meal_mass` + новые БЖУ), не создавая новую,
- отвечает обновлённой раскладкой.
- Если последнего приёма нет — мягко сообщить, что сначала нужно прислать фото.

Граница масс: разумный диапазон (например 1–5000 г); вне диапазона — попросить
скорректировать.

### Формат ответа (HTML, `parse_mode=HTML`)

```
🍽 Распознанные продукты:
• Рис (62%, уверенность 88%)
• Курица/утка (38%, уверенность 74%)

📊 На порцию 250 г:
🥩 Белки: 12.4 г
🧈 Жиры: 6.1 г
🌾 Углеводы: 41.8 г
🔥 Калории: 271 ккал

Чтобы уточнить массу порции, отправьте число в граммах.
```

`share = area_ratio*100`, уверенность — `confidence`. Жирный (`<b>`) для чисел.

---

## 10. Клиент HF Space — `hf_client.py` (КРИТИЧНО по части ошибок)

```python
from gradio_client import Client, handle_file

client = Client(HF_SPACE)  # инициализировать один раз при старте

result = client.predict(
    image=handle_file(tmp_path),
    conf_threshold=CONF_THRESHOLD,
    api_name="/predict",
)
```

**Парсинг результата:** в зависимости от версии `gradio_client` JSON-выход может
прийти как `dict` ИЛИ как путь к временному `.json`-файлу. Реализуй устойчивый
парсер: если `result` — строка/путь, прочитать и `json.loads`; если уже dict —
взять `result["detections"]`. Каждая детекция: `{"class": str, "confidence":
float, "area_ratio": float}`.

**Обработка отказов внешнего сервиса (обязательна, бот не должен падать):**

- HF Space недоступен / превышена квота бесплатного тарифа → поймать исключение,
  ответить пользователю «Сервис распознавания временно недоступен, попробуйте
  позже», залогировать. Процесс продолжает жить.
- Таймаут (`HF_TIMEOUT`) и сетевые ошибки → то же.
- Неизвестный класс в `detections` (нет в `NUTRIENT_TABLE`) → пропустить класс
  или показать как «не учтён», но не падать.

Логирование через стандартный `logging`.

---

## 11. Команды — `handlers/commands.py` и `handlers/history.py`

| Команда    | Поведение |
|------------|-----------|
| `/start`   | Приветствие + краткая инструкция (пришлите фото блюда). |
| `/help`    | Подробная справка: как фотографировать (сверху, хорошее освещение, без перекрытий), как уточнять массу, список команд. |
| `/today`   | Сводка БЖУ за сегодня с текстовыми прогресс-барами относительно целей. |
| `/week`    | Сводка за 7 дней + график калорий (matplotlib → PNG → отправить как фото). |
| `/history` | Последние 10 приёмов: время, продукты, масса, калории. |
| `/clear`   | Очистить историю текущего дня (подтверждение желательно). |
| `/goal`    | Установка целей БЖУ. |

### Прогресс-бары (`/today`)

```python
def progress_bar(current, target, width=10):
    ratio = min(current / target, 1.0) if target > 0 else 0
    filled = int(ratio * width)
    return "▰" * filled + "▱" * (width - filled)
```

Если цели не заданы — дефолты 2000/100/70/250. Формат сводки — калории, белки,
жиры, углеводы, каждый со своим баром и эмодзи (🔥🥩🧈🌾).

### `/goal`

Принимает значения целей. Реализуй простой вариант: `/goal 110 80 260 2200`
(белки жиры углеводы калории) ИЛИ диалог через aiogram FSM. Валидировать числа,
сохранять через `set_goals`. Если калории не переданы — посчитать по Атуотеру
из БЖУ.

### `/week` — график

`matplotlib.use("Agg")` (без дисплея). Построить бар/линию калорий по дням,
подписать дни, сохранить во временный PNG, отправить `FSInputFile`, удалить файл
в `finally`. Дни без данных — 0 (непрерывная ось).

---

## 12. VLESS-проксирование исходящего трафика (ОТДЕЛЬНЫЙ опциональный модуль)

Цель: дать возможность пропускать исходящие соединения бота (к `api.telegram.org`
и/или к `*.hf.space`) через VLESS, когда VPS не имеет прямого/стабильного доступа.
Должно **включаться флагом** `USE_PROXY` и при `false` ничего не менять в работе.

### 12.1. Принцип

Python-библиотеки **не** говорят на VLESS напрямую. Поэтому на том же хосте
поднимается клиент **Xray-core** (или sing-box) с VLESS-outbound и **локальными
inbound-прокси**, к которым подключается бот:

```
[бот: aiogram]  --SOCKS5 127.0.0.1:10808-->  ┐
                                              ├─ [Xray] --VLESS--> [VLESS-сервер] --> Интернет
[бот: gradio]   --HTTP   127.0.0.1:10809-->  ┘
```

Два локальных inbound нужны потому, что aiogram (aiohttp) удобно гонять через
SOCKS5 (`aiohttp_socks`), а `gradio_client` (httpx/requests) — через
`HTTP(S)_PROXY` env-переменные. Можно ограничиться одним SOCKS5, но HTTP-inbound
снимает зависимость от `httpx[socks]`.

### 12.2. Конфиг Xray (`proxy/xray-config.json`, шаблон)

Поля VLESS-сервера (адрес, порт, UUID, тип транспорта, security) зависят от
провайдера — их подставляет пользователь (проще всего: вставить свой `config.json`
от провайдера или сконвертировать `vless://`-ссылку). Шаблон с двумя локальными
inbound и маршрутизацией:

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

Это пример для **VLESS + TCP + Reality + Vision** (самый частый современный
вариант). Для **VLESS + WS + TLS** заменить `streamSettings` на
`{"network":"ws","security":"tls","wsSettings":{"path":"/path","headers":{"Host":"..."}},"tlsSettings":{"serverName":"..."}}`.
Routing-правило выше гонит через VLESS только трафик к Telegram и Hugging Face,
остальное — напрямую; при желании можно завернуть всё (убрать domain-правило и
сделать дефолтным `vless-proxy`).

### 12.3. Подключение бота к прокси

**aiogram** (через SOCKS5, требует `aiohttp_socks`):

```python
from aiogram import Bot
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

if USE_PROXY:
    session = AiohttpSession(proxy=PROXY_SOCKS)   # "socks5://127.0.0.1:10808"
else:
    session = None

bot = Bot(
    token=BOT_TOKEN,
    session=session,
    default=DefaultBotProperties(parse_mode=ParseMode.HTML),
)
```

**gradio_client** (через HTTP-прокси, проще всего через env до инициализации
`Client`):

```python
import os
if USE_PROXY:
    os.environ["HTTP_PROXY"]  = PROXY_HTTP   # "http://127.0.0.1:10809"
    os.environ["HTTPS_PROXY"] = PROXY_HTTP
# затем: client = Client(HF_SPACE)
```

Выставлять env **до** создания `Client(HF_SPACE)`, иначе httpx закэширует прямое
соединение.

### 12.4. Запуск Xray

Отдельный systemd-сервис (`deploy/xray.service`), бот зависит от него:

```ini
# xray.service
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

В юните бота добавить `After=xray.service` и `Wants=xray.service`, когда
`USE_PROXY=true`. Бот при старте может (опционально) проверять доступность
локального прокси-порта и логировать предупреждение, если порт закрыт.

---

## 13. Точка входа — `main.py`

```python
async def main():
    bot = Bot(...)  # с учётом USE_PROXY, раздел 12.3
    dp = Dispatcher()
    dp.include_router(commands.router)
    dp.include_router(photos.router)
    dp.include_router(history.router)
    await init_db()
    await bot.delete_webhook(drop_pending_updates=True)  # КРИТИЧНО перед polling
    await dp.start_polling(bot)
```

`logging.basicConfig(level=logging.INFO)`. Порядок подключения роутеров важен:
числовое уточнение массы (`photos`) не должно перехватываться текстовыми
хендлерами других роутеров.

---

## 14. HF Space `app.py` (СПРАВОЧНО — другой репозиторий, бот его не разворачивает)

Контракт, которому бот доверяет: вход `image` (PIL) + `conf_threshold` (float),
эндпоинт `api_name="/predict"`, выход — JSON `{"detections": [{"class",
"confidence", "area_ratio"}, ...]}`, где `class ∈ CLASS_NAMES`. ONNX-инференс на
`onnxruntime` (CPUExecutionProvider), вход 640×640, NMS + фильтр по confidence,
`area_ratio = mask.sum()/mask.size`. Если будешь генерировать и его — соблюдай
этот контракт точно, иначе бот сломается.

---

## 15. Развёртывание (`deploy/food-bju-bot.service`)

VPS Ubuntu 22.04, 1 vCPU, 1 ГБ RAM достаточно. systemd с автоперезапуском:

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

---

## 16. Чек-лист критических моментов (без них работает неверно)

1. **aiogram 3.x**, не 2.x (Router/`F`/`DefaultBotProperties`).
2. `delete_webhook(drop_pending_updates=True)` перед `start_polling`.
3. `message.photo[-1]` — максимальное разрешение.
4. Временные файлы фото/графика удалять в `finally`.
5. Дата «сегодня» — `date('now','localtime')`, не UTC.
6. Нормировка `area_ratio` перед расчётом БЖУ; защита от `total_area == 0`.
7. Формула Атуотера 4/9/4; нутриенты на 100 г.
8. Совпадение ключей `CLASS_NAMES` / `NUTRIENT_TABLE` / `RU_NAMES` (assert).
9. Устойчивый парсинг ответа `gradio_client` (dict ИЛИ путь к JSON).
10. Graceful-обработка отказа/таймаута HF Space — бот не падает.
11. Хендлер «прислали число» → пересчёт массы **последнего** приёма (UPDATE, не INSERT).
12. Пустой `detections` → дружелюбная подсказка по съёмке.
13. `parse_mode=HTML` согласован с разметкой ответов.
14. `matplotlib.use("Agg")` для `/week`.
15. VLESS — отдельный модуль под `USE_PROXY`; при `false` поведение не меняется;
    env-прокси для gradio выставлять **до** `Client(HF_SPACE)`.

---

## 17. Вне рамок MVP (зафиксировано как «не делать сейчас»)

Очередь задач (Redis + arq), мониторинг (Prometheus/Grafana/Sentry),
canary-обновление модели, режим «врач–пациент», REST API, сканирование
штрих-кодов, автооценка массы по depth, расширение классов > 25. Это
перспективы развития из работы, не входят в текущую реализацию.
