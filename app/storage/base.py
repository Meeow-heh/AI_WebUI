"""
Абстрактный интерфейс хранилища
"""

from abc import ABC, abstractmethod
from typing import Optional
from ..models import Dialog, Message


class BaseStorage(ABC):
    """Базовый класс для всех реализаций хранилища"""

    @abstractmethod
    async def init(self) -> None:
        """Инициализация хранилища (создание таблиц и т.д.)"""
        pass

    @abstractmethod
    async def close(self) -> None:
        """Закрытие соединений"""
        pass

    # --- Диалоги ---

    @abstractmethod
    async def create_dialog(self, user_id: str) -> Dialog:
        """Создаёт новый диалог"""
        pass

    @abstractmethod
    async def get_dialog(self, dialog_id: str, user_id: str) -> Optional[Dialog]:
        """Получает диалог по ID"""
        pass

    @abstractmethod
    async def get_active_dialog(self, user_id: str) -> Optional[Dialog]:
        """Получает активный (не архивный) диалог пользователя"""
        pass

    @abstractmethod
    async def get_archived_dialogs(self, user_id: str, limit: int = 50) -> list[Dialog]:
        """Получает архивные диалоги"""
        pass

    @abstractmethod
    async def archive_dialog(self, dialog_id: str) -> None:
        """Архивирует диалог"""
        pass

    @abstractmethod
    async def delete_dialog(self, dialog_id: str, user_id: str) -> bool:
        """Удаляет диалог"""
        pass

    # --- Сообщения ---

    @abstractmethod
    async def add_message(self, dialog_id: str, message: Message) -> None:
        """Добавляет сообщение в диалог"""
        pass

    @abstractmethod
    async def get_messages(self, dialog_id: str, limit: int = 100) -> list[Message]:
        """Получает сообщения диалога"""
        pass
