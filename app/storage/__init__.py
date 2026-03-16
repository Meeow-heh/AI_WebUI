"""
Storage module - абстракция хранилища
"""

from typing import Optional
from .base import BaseStorage
from .sqlite import SQLiteStorage
from ..config import get_config

_storage: Optional[BaseStorage] = None


def get_storage() -> BaseStorage:
    """Возвращает singleton хранилища"""
    global _storage

    if _storage is None:
        config = get_config()

        if config.storage.type == "sqlite":
            _storage = SQLiteStorage(config.storage.sqlite.path)
        else:
            raise ValueError(f"Unknown storage type: {config.storage.type}")

    return _storage


__all__ = ["get_storage", "BaseStorage"]
