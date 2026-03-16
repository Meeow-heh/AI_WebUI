"""
Клиент для взаимодействия с OpenWebUI API
"""

import httpx
from typing import AsyncGenerator, Optional
import json
import logging

from .config import get_config

logger = logging.getLogger("uvicorn.error")


class OpenWebUIClient:
    """Асинхронный клиент OpenWebUI API"""

    def __init__(self, jwt_token: str):
        self.config = get_config()
        self.jwt_token = jwt_token
        self.base_url = self.config.openwebui.base_url
        self.model = self.config.openwebui.model

    def _get_headers(self) -> dict:
        return {
            "Authorization": f"Bearer {self.jwt_token}",
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        }

    def _log_request(self, method: str, url: str, payload: dict):
        """Логирование запроса (синхронно, вызываем вручную)"""
        logger.info(f"📤 {method} {url}")
        body_preview = json.dumps(payload, ensure_ascii=False)[:500]
        logger.info(f"Body: {body_preview}")

    async def chat_completion_stream(
            self,
            messages: list[dict],
            system_prompt: Optional[str] = None
    ) -> AsyncGenerator[dict, None]:
        """
        Streaming chat completion
        Yields chunks с контентом и sources
        """
        # Формируем сообщения
        full_messages = []

        # Системный промпт
        if system_prompt:
            full_messages.append({
                "role": "system",
                "content": system_prompt
            })
        elif self.config.chat.system_prompt:
            full_messages.append({
                "role": "system",
                "content": self.config.chat.system_prompt
            })

        full_messages.extend(messages)

        payload = {
            "model": self.model,
            "messages": full_messages,
            "stream": True
        }

        url = f"{self.base_url}/api/chat/completions"

        # Логируем вручную (без event_hooks)
        self._log_request("POST", url, payload)

        timeout = httpx.Timeout(
            connect=self.config.openwebui.timeout.connect,
            read=self.config.openwebui.timeout.read,
            write=10.0,
            pool=10.0
        )

        async with httpx.AsyncClient(timeout=timeout) as client:
            try:
                async with client.stream(
                        "POST",
                        url,
                        json=payload,
                        headers=self._get_headers()
                ) as response:

                    logger.info(f"📥 Response status: {response.status_code}")

                    if response.status_code != 200:
                        error_text = await response.aread()
                        logger.error(f"API Error: {error_text.decode('utf-8', errors='replace')}")
                        yield {
                            "type": "error",
                            "content": f"Ошибка API: {response.status_code}"
                        }
                        return

                    collected_sources = []
                    buffer = ""

                    async for chunk in response.aiter_text():
                        buffer += chunk

                        # Разбираем построчно
                        while "\n" in buffer:
                            line, buffer = buffer.split("\n", 1)
                            line = line.strip()

                            if not line:
                                continue

                            # SSE формат: "data: {...}"
                            if line.startswith("data:"):
                                data_str = line[5:].strip()

                                if data_str == "[DONE]":
                                    yield {
                                        "type": "done",
                                        "sources": collected_sources
                                    }
                                    logger.info(f"[OPEN_WEB_UI_CLI] collected sources:{collected_sources}")
                                    return

                                try:
                                    data = json.loads(data_str)

                                    # Обработка контента
                                    if "choices" in data:
                                        for choice in data["choices"]:
                                            # Streaming format
                                            delta = choice.get("delta", {})
                                            content = delta.get("content")

                                            # Non-streaming format (fallback)
                                            if content is None:
                                                message = choice.get("message", {})
                                                content = message.get("content")

                                            if content:
                                                yield {
                                                    "type": "content",
                                                    "content": content
                                                }

                                            # Проверяем finish_reason
                                            finish_reason = choice.get("finish_reason")
                                            if finish_reason == "stop":
                                                # Не выходим сразу, ждём [DONE] или sources
                                                pass

                                    # Извлекаем sources (разные форматы OpenWebUI)
                                    sources_data = data.get("sources")
                                    if isinstance(sources_data, list):
                                        collected_sources.extend(sources_data)
                                    elif sources_data is not None:
                                        collected_sources.append(sources_data)

                                    citations_data = data.get("citations")
                                    if isinstance(citations_data, list):
                                        collected_sources.extend(citations_data)
                                    elif citations_data is not None:
                                        collected_sources.append(citations_data)

                                    # OpenWebUI может передавать metadata
                                    metadata = data.get("metadata")
                                    if isinstance(metadata, dict):
                                        meta_sources = metadata.get("sources")
                                        if isinstance(meta_sources, list):
                                            collected_sources.extend(meta_sources)
                                        elif meta_sources is not None:
                                            collected_sources.append(meta_sources)

                                except json.JSONDecodeError as e:
                                    logger.debug(f"JSON parse skip: {data_str[:100]}")
                                    continue

                            # Некоторые версии OpenWebUI отправляют просто JSON без "data:"
                            elif line.startswith("{"):
                                try:
                                    data = json.loads(line)
                                    if "choices" in data:
                                        for choice in data["choices"]:
                                            delta = choice.get("delta", {})
                                            content = delta.get("content", "")
                                            if content:
                                                yield {
                                                    "type": "content",
                                                    "content": content
                                                }
                                except json.JSONDecodeError:
                                    pass

                    # Если дошли до конца без [DONE]
                    if collected_sources or True:  # Всегда отправляем done
                        yield {
                            "type": "done",
                            "sources": collected_sources
                        }

            except httpx.ReadTimeout:
                logger.error("Read timeout")
                yield {
                    "type": "error",
                    "content": "Превышено время ожидания ответа"
                }
            except httpx.ConnectError as e:
                logger.error(f"Connection error: {e}")
                yield {
                    "type": "error",
                    "content": "Ошибка соединения с сервером"
                }
            except Exception as e:
                logger.exception(f"Unexpected error: {e}")
                yield {
                    "type": "error",
                    "content": f"Ошибка: {str(e)}"
                }

    async def chat_completion(
            self,
            messages: list[dict],
            system_prompt: Optional[str] = None
    ) -> dict:
        """
        Non-streaming chat completion
        Возвращает полный ответ
        """
        full_messages = []

        if system_prompt:
            full_messages.append({"role": "system", "content": system_prompt})
        elif self.config.chat.system_prompt:
            full_messages.append({"role": "system", "content": self.config.chat.system_prompt})

        full_messages.extend(messages)

        payload = {
            "model": self.model,
            "messages": full_messages,
            "stream": False
        }

        url = f"{self.base_url}/api/chat/completions"
        self._log_request("POST", url, payload)

        timeout = httpx.Timeout(
            connect=self.config.openwebui.timeout.connect,
            read=self.config.openwebui.timeout.read,
            write=10.0,
            pool=10.0
        )

        async with httpx.AsyncClient(timeout=timeout) as client:
            try:
                response = await client.post(
                    url,
                    json=payload,
                    headers=self._get_headers()
                )

                logger.info(f"📥 Response status: {response.status_code}")

                if response.status_code != 200:
                    error_text = response.text
                    logger.error(f"API Error: {error_text}")
                    return {"error": f"API error: {response.status_code}"}

                return response.json()

            except Exception as e:
                logger.exception(f"Error: {e}")
                return {"error": str(e)}
