"""
Модели данных приложения
"""
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional

class MessageRole(str, Enum):
    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"

@dataclass
class Message:
    role: MessageRole
    content: str  # Исходный markdown/text
    rendered_html: str = ""  # Готовый HTML для отображения
    sources: list = field(default_factory=list)
    timestamp: datetime = field(default_factory=datetime.now)

@dataclass
class Dialog:
    id: str
    user_id: str
    messages: list[Message]
    created_at: datetime
    updated_at: datetime
    is_archived: bool = False
