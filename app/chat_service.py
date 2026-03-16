# ============================================================
# >>> FILE: app/chat_service.py
# ============================================================
"""
Сервис управления чатами
"""
import logging
from typing import Optional, AsyncGenerator
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
import re
import markdown

from .storage import get_storage
from .openwebui_client import OpenWebUIClient
from .plant_service import get_plant_service, PlantInfo, SourceReference
from .config import get_config
from .models import Message, MessageRole, Dialog
from .response_filter import create_filter

logger = logging.getLogger("uvicorn.error")


class ChatService:
    """Сервис для управления чатами"""

    def __init__(self):
        self.config = get_config()
        self.storage = get_storage()
        self.plant_service = get_plant_service()
        # Паттерн для удаления citation markers [N] - захватываем с окружающими пробелами
        self.citation_pattern = re.compile(r'\s*\[(\d+)\](?=\s|[.,;:!?\)]|$)')
        # Паттерн для извлечения номеров цитат
        self.citation_extract_pattern = re.compile(r'\[(\d+)\]')

    async def get_or_create_active_dialog(self, user_id: str) -> Dialog:
        """Получает активный диалог или создаёт новый"""
        dialog = await self.storage.get_active_dialog(user_id)

        if dialog is None:
            dialog = await self.storage.create_dialog(user_id)

        return dialog

    async def get_archived_dialogs(self, user_id: str, limit: int = 50) -> list[Dialog]:
        """Получает архивные диалоги пользователя"""
        return await self.storage.get_archived_dialogs(user_id, limit)

    async def get_dialog_by_id(self, dialog_id: str, user_id: str) -> Optional[Dialog]:
        """Получает диалог по ID"""
        return await self.storage.get_dialog(dialog_id, user_id)

    async def start_new_dialog(self, user_id: str) -> Dialog:
        """Архивирует текущий диалог и создаёт новый"""
        current = await self.storage.get_active_dialog(user_id)
        if current and current.messages:
            await self.storage.archive_dialog(current.id)

        return await self.storage.create_dialog(user_id)

    def _extract_used_citations(self, content: str) -> set[int]:
        """Извлекает номера цитат, использованных в тексте"""
        matches = self.citation_extract_pattern.findall(content)
        return {int(m) for m in matches}

    def _remove_citations(self, content: str, strip_edges: bool = True) -> str:
        """
        Удаляет [N] из текста.

        Args:
            content: Исходный текст
            strip_edges: Если True, удаляет пробелы с краёв (для финального рендера).
                        Если False, сохраняет пробелы (для стриминговых чанков).
        """
        # Заменяем [N] на пустую строку, сохраняя один пробел если нужно
        result = self.citation_pattern.sub('', content)
        # Убираем двойные пробелы
        result = re.sub(r'  +', ' ', result)
        if strip_edges:
            result = result.strip()
        return result

    def _build_sources_html(self, references: list[SourceReference]) -> str:
        """
        Строит HTML-блок со списком источников.
        Каждая картинка на отдельной строке, без дублей.
        """
        if not references:
            return ""

        lines = ['<div class="sources-section">', '<h4>📚 Изображения и ссылки </h4>', '<div class="sources-list">']

        for ref in references:
            # Формируем номера цитат
            citation_nums = ', '.join(f'[{n}]' for n in ref.citation_numbers)

            # Формируем название (может быть несколько растений)
            if ref.plant_names:
                name = '; '.join(ref.plant_names)
            else:
                name = ref.article_id

            # Экранируем HTML в названии
            name_escaped = self._escape_html(name)

            lines.append(
                f'<div class="source-item">'
                f'<span class="source-citations">{citation_nums}</span>'
                f'<img src="{ref.image_path}" alt="{name_escaped}" class="source-image" title="{name_escaped}">'
                f'<span class="source-name">{name_escaped}</span>'
                f'</div>'
            )

        lines.append('</div></div>')
        return '\n'.join(lines)

    def _escape_html(self, text: str) -> str:
        """Экранирует HTML-символы"""
        return (text
                .replace('&', '&')
                .replace('<', '<')
                .replace('>', '>')
                .replace('"', '"')
                .replace("'", '&#39;'))

    def _render_message_html(self, content: str, sources: list) -> str:
        """
        Рендерит полный HTML сообщения:
        1. Извлекает использованные номера цитат
        2. Удаляет [N] из текста
        3. Конвертирует markdown в HTML
        4. Добавляет блок источников (только использованных) в конце
        """
        # Извлекаем номера цитат ДО удаления
        used_citations = self._extract_used_citations(content)

        # Удаляем citations из текста
        clean_content = self._remove_citations(content, strip_edges=True)

        # Конвертируем markdown в HTML
        html_content = markdown.markdown(clean_content, extensions=['tables', 'fenced_code'])

        # Строим блок источников только для использованных цитат
        if sources and used_citations:
            references = self.plant_service.build_source_references(sources, used_citations)
            sources_html = self._build_sources_html(references)
            if sources_html:
                html_content += '\n' + sources_html

        return html_content

    def _needs_html_regeneration(self, message: Message) -> bool:
        """
        Проверяет, нужно ли перегенерировать HTML для сообщения.

        Возвращает True если:
        - rendered_html пустой но есть content
        - rendered_html содержит article_id (art_XX) вместо названий растений в source-name
        - в content есть citation markers [N] но в rendered_html их нет (потеряны при старом рендере)
        """
        if not message.rendered_html:
            return bool(message.content)

        # Проверяем, есть ли art_XX в source-name (признак отсутствия названий)
        if '>art_' in message.rendered_html and 'source-name' in message.rendered_html:
            return True

        # Проверяем, есть ли sources-section вообще когда должен быть
        if message.sources:
            used_citations = self._extract_used_citations(message.content)
            if used_citations and 'sources-section' not in message.rendered_html:
                return True

        return False

    def ensure_messages_rendered(self, dialog: Dialog) -> Dialog:
        """
        Проверяет и регенерирует rendered_html для сообщений если нужно.
        Возвращает тот же объект диалога (мутирует на месте).
        """
        for message in dialog.messages:
            if message.role == MessageRole.ASSISTANT:
                if self._needs_html_regeneration(message):
                    logger.debug(f"Regenerating HTML for message in dialog {dialog.id}")
                    message.rendered_html = self._render_message_html(
                        message.content,
                        message.sources
                    )
        return dialog

    async def send_message_stream(
            self,
            user_id: str,
            jwt_token: str,
            message_content: str
    ) -> AsyncGenerator[dict, None]:
        """
        Отправляет сообщение и стримит ответ.
        Yields events: {type: "content"|"sources"|"done"|"error", ...}
        """
        dialog = await self.get_or_create_active_dialog(user_id)

        # Сохраняем сообщение пользователя
        user_message = Message(
            role=MessageRole.USER,
            content=message_content,
            rendered_html=f'<p>{self._escape_html(message_content)}</p>'
        )
        await self.storage.add_message(dialog.id, user_message)

        # Формируем историю для контекста
        context_messages = await self._build_context(dialog.id)

        # Создаём клиент OpenWebUI
        client = OpenWebUIClient(jwt_token)

        # Создаём фильтр для placeholder-фраз
        response_filter = create_filter()

        # Собираем полный ответ
        full_response = ""
        all_sources = []
        has_error = False

        try:
            async for chunk in client.chat_completion_stream(context_messages):
                if chunk["type"] == "content":
                    raw_content = chunk["content"]
                    filtered_content = response_filter.process(raw_content)

                    if filtered_content:
                        full_response += filtered_content
                        # Отправляем контент без [N] для плавного отображения
                        # НЕ используем strip_edges=True чтобы сохранить пробелы между чанками
                        clean_chunk = self._remove_citations(filtered_content, strip_edges=False)
                        if clean_chunk:
                            yield {
                                "type": "content",
                                "content": clean_chunk
                            }

                elif chunk["type"] == "done":
                    remaining = response_filter.flush()
                    if remaining:
                        full_response += remaining
                        clean_remaining = self._remove_citations(remaining, strip_edges=False)
                        if clean_remaining:
                            yield {
                                "type": "content",
                                "content": clean_remaining
                            }

                    all_sources = chunk.get("sources", [])

                    logger.info(f"[CHAT_SERVICE]: full_response = {full_response}")

                    # Извлекаем использованные цитаты
                    used_citations = self._extract_used_citations(full_response)
                    logger.info(f"[CHAT_SERVICE]: used_citations = {used_citations}")

                    # Сохраняем ответ ассистента с готовым HTML
                    if full_response.strip():
                        rendered_html = self._render_message_html(full_response, all_sources)

                        assistant_message = Message(
                            role=MessageRole.ASSISTANT,
                            content=full_response,
                            rendered_html=rendered_html,
                            sources=all_sources
                        )
                        await self.storage.add_message(dialog.id, assistant_message)

                    # Отправляем источники клиенту для рендера (только использованные)
                    if all_sources and used_citations:
                        references = self.plant_service.build_source_references(all_sources, used_citations)
                        if references:
                            yield {
                                "type": "sources",
                                "sources": [
                                    {
                                        "article_id": ref.article_id,
                                        "image": ref.image_path,
                                        "names": ref.plant_names,
                                        "citations": ref.citation_numbers
                                    }
                                    for ref in references
                                ]
                            }

                    filter_stats = response_filter.get_stats()
                    yield {
                        "type": "done",
                        "filter_stats": filter_stats if filter_stats["filtered_count"] > 0 else None
                    }

                elif chunk["type"] == "error":
                    has_error = True
                    yield chunk

        except Exception as e:
            has_error = True
            yield {
                "type": "error",
                "content": f"Ошибка: {str(e)}"
            }

    async def _build_context(self, dialog_id: str) -> list[dict]:
        """Строит контекст из истории сообщений."""
        messages = await self.storage.get_messages(
            dialog_id,
            limit=self.config.chat.max_messages_in_context
        )

        context = []
        for msg in messages:
            context.append({
                "role": msg.role.value,
                "content": msg.content  # Используем исходный content для контекста
            })

        return context


# Singleton
_chat_service: Optional[ChatService] = None


def get_chat_service() -> ChatService:
    global _chat_service
    if _chat_service is None:
        _chat_service = ChatService()
    return _chat_service
