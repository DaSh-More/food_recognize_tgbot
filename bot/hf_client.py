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
