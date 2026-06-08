# Design delta — Food BJU Telegram bot

Date: 2026-06-08

This document is a thin layer on top of the authoritative spec [`speca.md`](../../../speca.md).
The spec fully fixes architecture, DB schema, algorithms, response formats, and error
handling. Implementation follows `speca.md` §1–16 verbatim. This delta only records the
decisions the spec deliberately leaves open, the test strategy, and the build sequence.

## Scope

- **In:** everything in `speca.md` §1–16.
- **Out:** HF Space `app.py` (§14 — different repo; the bot only consumes its JSON
  contract). All §17 "вне рамок MVP" items.

## Resolved decisions

1. **VLESS proxy (§12) — implement fully now.** `USE_PROXY` branches in `config.py`,
   `main.py` (aiogram `AiohttpSession(proxy=...)`), and `hf_client.py` (`HTTP(S)_PROXY`
   env set **before** `Client(HF_SPACE)`). Ship `proxy/xray-config.json` template and
   `deploy/xray.service`. With `USE_PROXY=false`, runtime behavior is unchanged (no
   session proxy, no env vars set).
2. **`/goal` — positional arguments.** `/goal <protein> <fat> <carbs> [calories]`.
   Calories optional → computed via Atwater (4/9/4) from the macros. Validate numbers;
   on bad input show usage. Persist via `set_goals` UPSERT. No FSM.
3. **Tests — TDD on the pure core only.** Handlers, DB, and network are verified
   manually against the §16 checklist.

## Test strategy

Pure, deterministic logic is covered with `pytest`:

- `tests/test_nutrients.py`
  - `calculate_nutrients`: area-ratio normalization (shares need not sum to 1),
    `total_area == 0` → all zeros, Atwater 4/9/4 calories, unknown class skipped
    (not a crash).
  - Module-import invariant: key sets of `CLASS_NAMES` / `NUTRIENT_TABLE` / `RU_NAMES`
    are identical (the `assert` from §8 actually fires).
- `tests/test_hf_parsing.py`
  - Resilient parser yields the same `detections` list for both shapes: a `dict`
    result and a path to a `.json` file. Malformed/empty input → empty list, no raise.
- `tests/test_format.py`
  - `progress_bar` clamping: 0, partial fill, `current >= target`, `target == 0`.

Not automated (manual verification): aiogram handlers, SQLite layer, live HF calls,
matplotlib rendering, proxy routing.

## Build sequence

Each milestone is independently runnable/testable. Riskiest pure logic first.

1. **Scaffold** — `bot/` package tree (§4), `requirements.txt` (§6), `.env.example`
   (§5), `.gitignore` (`data/`, `.env`, `__pycache__/`, `*.pyc`), `config.py` with type
   coercion (`DEFAULT_PORTION_G`→int, `CONF_THRESHOLD`→float, `USE_PROXY`→bool) and
   validation (fail loudly on empty `BOT_TOKEN`).
2. **Pure core (TDD)** — `nutrients.py`: 25 `CLASS_NAMES` (exact order, indices 0–24),
   `RU_NAMES`, `NUTRIENT_TABLE` with USDA per-100g values, import-time invariant assert,
   `calculate_nutrients`. Tests green before moving on.
3. **Data layer** — `database.py`: `init_db` (idempotent schema + index), `save_meal`
   (returns row id; `json.dumps(..., ensure_ascii=False)`), `get_today_summary`
   (`date(created_at)=date('now','localtime')`, None→0.0), `get_week` (7 days, Python-side
   gap fill), `get_history`, `clear_today`, `get_goals`/`set_goals` (UPSERT),
   `update_last_meal_mass`/`get_last_meal`.
4. **HF client** — `hf_client.py`: single `Client` init at startup, resilient parser
   (dict OR json-path), graceful handling of unavailable/quota/timeout/network → user
   message + log, process survives. Unknown class skipped.
5. **Handlers** —
   - `commands.py`: `/start`, `/help`, `/goal` (positional), `/clear` (with confirm).
   - `photos.py`: `F.photo` flow (immediate ack → `photo[-1]` → temp download →
     HF → parse → empty-list friendly message → `calculate_nutrients` →
     HTML formatted reply → `save_meal` → remember last meal; temp file `os.unlink`
     in `finally`). Numeric-text handler → recompute mass of **last** meal
     (UPDATE, not INSERT), 1–5000 g bounds, "send a photo first" if none.
   - `history.py`: `/today` (progress bars vs goals), `/week`
     (`matplotlib.use("Agg")` → PNG → `FSInputFile` → unlink in `finally`),
     `/history` (last 10).
6. **Entry point** — `main.py`: router include order so the photos numeric handler is
   not shadowed by other text handlers; `init_db()` then
   `delete_webhook(drop_pending_updates=True)` then `start_polling`;
   `logging.basicConfig(level=INFO)`; `DefaultBotProperties(parse_mode=HTML)`;
   `USE_PROXY`-aware session.
7. **Proxy + deploy** — `proxy/xray-config.json` (Reality+Vision template, two local
   inbounds), `deploy/xray.service`, `deploy/food-bju-bot.service` (with
   `After=/Wants=xray.service`).
8. **README** — setup, env vars, local run, systemd install, proxy notes.

## Isolation

Implementation runs on a dedicated branch in a git worktree (per global working rules).
