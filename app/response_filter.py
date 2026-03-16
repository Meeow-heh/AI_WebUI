# app/response_filter.py
"""
Стриминговый фильтр для удаления placeholder-фраз из ответов модели.

Логика:
- До достижения min_content_length символов - пропускаем всё как есть
- После порога - начинаем отслеживать потенциальные совпадения с placeholder-фразами
- Если начало чанка совпадает с началом какой-либо фразы - буферизируем
- При полном совпадении - отбрасываем фразу
- При несовпадении - выпускаем буфер
"""

import logging
from dataclasses import dataclass, field
from typing import Optional

from .config import ResponseFilterConfig

logger = logging.getLogger("uvicorn.error")


@dataclass
class StreamingFilter:
    """
    Фильтр для стриминговой обработки ответов.

    Использование:
        filter = StreamingFilter(config)
        for chunk in stream:
            result = filter.process(chunk)
            if result:
                yield result
        # В конце обязательно вызвать flush()
        final = filter.flush()
        if final:
            yield final
    """
    config: ResponseFilterConfig

    # Внутреннее состояние
    _total_chars: int = field(default=0, init=False)
    _buffer: str = field(default="", init=False)
    _filtered_phrases: list[str] = field(default_factory=list, init=False)

    def process(self, chunk: str) -> Optional[str]:
        """
        Обрабатывает очередной чанк текста.

        Возвращает:
        - строку для вывода (может быть пустой)
        - None если нужно подождать больше данных
        """
        if not self.config.enabled or not chunk:
            self._total_chars += len(chunk)
            return chunk

        # Добавляем чанк в буфер
        self._buffer += chunk

        # До порога - выводим всё сразу
        if self._total_chars < self.config.min_content_length:
            chars_to_release = min(
                len(self._buffer),
                self.config.min_content_length - self._total_chars
            )

            if chars_to_release > 0:
                result = self._buffer[:chars_to_release]
                self._buffer = self._buffer[chars_to_release:]
                self._total_chars += len(result)

                # Если буфер ещё остался и мы достигли порога,
                # нужно проверить его на placeholder
                if self._buffer and self._total_chars >= self.config.min_content_length:
                    extra = self._process_buffer()
                    if extra:
                        result += extra

                return result
            return ""

        # После порога - проверяем буфер на placeholder
        return self._process_buffer()

    def _process_buffer(self) -> str:
        """
        Обрабатывает буфер после достижения порога.
        Возвращает текст, который можно безопасно выводить.
        """
        if not self._buffer:
            return ""

        # Проверяем, является ли буфер началом какой-либо placeholder-фразы
        # или содержит placeholder внутри

        result = ""

        while self._buffer:
            # Ищем placeholder-фразы в буфере
            match_info = self._find_placeholder_match()

            if match_info is None:
                # Нет совпадений - проверяем, может ли буфер быть началом фразы
                potential_match_len = self._get_potential_match_length()

                if potential_match_len > 0:
                    # Буфер может быть началом placeholder - оставляем в буфере
                    safe_len = len(self._buffer) - potential_match_len
                    if safe_len > 0:
                        result += self._buffer[:safe_len]
                        self._total_chars += safe_len
                        self._buffer = self._buffer[safe_len:]
                    break
                else:
                    # Буфер точно не placeholder - выводим всё
                    result += self._buffer
                    self._total_chars += len(self._buffer)
                    self._buffer = ""
            else:
                # Найдено совпадение
                start_pos, end_pos, phrase = match_info

                if end_pos <= len(self._buffer):
                    # Полное совпадение - удаляем фразу
                    result += self._buffer[:start_pos]
                    self._total_chars += start_pos
                    self._buffer = self._buffer[end_pos:]
                    self._filtered_phrases.append(phrase)

                    if self.config.log_filtering:
                        logger.info(
                            #f"🔇 Filtered placeholder phrase: '{phrase[:50]}...' "
                            f"🔇 Filtered placeholder phrase: '{phrase}...' "
                            f"at position {self._total_chars}"
                        )
                else:
                    # Частичное совпадение в конце буфера - ждём ещё данных
                    if start_pos > 0:
                        result += self._buffer[:start_pos]
                        self._total_chars += start_pos
                        self._buffer = self._buffer[start_pos:]
                    break

        return result

    def _find_placeholder_match(self) -> Optional[tuple[int, int, str]]:
        """
        Ищет placeholder-фразу в буфере.

        Возвращает (start_pos, end_pos, phrase) или None.
        """
        for phrase in self.config.placeholder_phrases:
            # Ищем полное вхождение
            pos = self._buffer.find(phrase)
            if pos != -1:
                return (pos, pos + len(phrase), phrase)

            # Проверяем, заканчивается ли буфер началом фразы
            for i in range(1, min(len(phrase), len(self._buffer)) + 1):
                if self._buffer.endswith(phrase[:i]):
                    # Это может быть начало фразы
                    start_pos = len(self._buffer) - i
                    return (start_pos, start_pos + len(phrase), phrase)

        return None

    def _get_potential_match_length(self) -> int:
        """
        Проверяет, может ли конец буфера быть началом placeholder-фразы.
        Возвращает длину потенциального совпадения (0 если нет).
        """
        max_match = 0

        for phrase in self.config.placeholder_phrases:
            # Проверяем суффиксы буфера против префиксов фразы
            for i in range(1, min(len(phrase), len(self._buffer)) + 1):
                if self._buffer[-i:] == phrase[:i]:
                    max_match = max(max_match, i)

        return max_match

    def flush(self) -> str:
        """
        Завершает обработку и возвращает оставшийся буфер.
        Вызывается в конце стрима.
        """
        if not self._buffer:
            return ""

        # Проверяем, не является ли остаток буфера placeholder-фразой
        for phrase in self.config.placeholder_phrases:
            if self._buffer.strip() == phrase.strip():
                self._filtered_phrases.append(phrase)
                if self.config.log_filtering:
                    logger.info(
                        f"🔇 Filtered placeholder phrase at end: '{phrase[:50]}...'"
                    )
                self._buffer = ""
                return ""

            # Удаляем фразу, если она в конце
            if self._buffer.rstrip().endswith(phrase.rstrip()):
                # Находим позицию фразы
                stripped_phrase = phrase.rstrip()
                pos = self._buffer.rstrip().rfind(stripped_phrase)
                if pos != -1:
                    result = self._buffer[:pos]
                    self._filtered_phrases.append(phrase)
                    if self.config.log_filtering:
                        logger.info(
                            f"🔇 Filtered placeholder phrase at end: '{phrase[:50]}...'"
                        )
                    self._buffer = ""
                    return result

        result = self._buffer
        self._buffer = ""
        return result

    @property
    def filtered_count(self) -> int:
        """Количество отфильтрованных фраз"""
        return len(self._filtered_phrases)

    @property
    def total_processed(self) -> int:
        """Общее количество обработанных символов"""
        return self._total_chars

    def get_stats(self) -> dict:
        """Возвращает статистику фильтрации"""
        return {
            "total_chars": self._total_chars,
            "filtered_phrases": self._filtered_phrases.copy(),
            "filtered_count": len(self._filtered_phrases)
        }


def create_filter() -> StreamingFilter:
    """Создаёт фильтр с текущей конфигурацией"""
    from .config import get_config
    config = get_config()
    return StreamingFilter(config.response_filter)
