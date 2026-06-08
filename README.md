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

При работе через прокси рекомендуется усилить зависимость юнита бота от Xray —
добавьте в `[Unit]` файла `deploy/food-bju-bot.service` строку
`Wants=xray.service` (в дополнение к уже имеющемуся `After=...xray.service`),
чтобы systemd поднимал Xray вместе с ботом.
