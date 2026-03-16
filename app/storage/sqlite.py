"""
SQLite реализация хранилища
"""

import aiosqlite
import json
import uuid
from datetime import datetime
from typing import Optional
from pathlib import Path

from .base import BaseStorage
from ..models import Dialog, Message, MessageRole


class SQLiteStorage(BaseStorage):
    """SQLite хранилище для чатов"""

    def __init__(self, db_path: str):
        self.db_path = db_path
        self._connection: Optional[aiosqlite.Connection] = None

    async def _get_connection(self) -> aiosqlite.Connection:
        if self._connection is None:
            self._connection = await aiosqlite.connect(self.db_path)
            self._connection.row_factory = aiosqlite.Row
        return self._connection

    async def init(self) -> None:
        """Создаёт таблицы"""
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)

        conn = await self._get_connection()

        await conn.execute("""
            CREATE TABLE IF NOT EXISTS dialogs (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                is_archived INTEGER DEFAULT 0
            )
        """)

        await conn.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id TEXT PRIMARY KEY,
                dialog_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                rendered_html TEXT DEFAULT '',
                sources TEXT DEFAULT '[]',
                timestamp TEXT NOT NULL,
                FOREIGN KEY (dialog_id) REFERENCES dialogs(id) ON DELETE CASCADE
            )
        """)

        # Миграция: добавляем колонку rendered_html если её нет
        try:
            await conn.execute("ALTER TABLE messages ADD COLUMN rendered_html TEXT DEFAULT ''")
            await conn.commit()
        except Exception:
            pass  # Колонка уже существует

        # Индексы
        await conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_dialogs_user 
            ON dialogs(user_id, is_archived, updated_at DESC)
        """)

        await conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_messages_dialog 
            ON messages(dialog_id, timestamp ASC)
        """)

        await conn.commit()

    async def close(self) -> None:
        if self._connection:
            await self._connection.close()
            self._connection = None

    # --- Диалоги ---

    async def create_dialog(self, user_id: str) -> Dialog:
        conn = await self._get_connection()

        dialog_id = str(uuid.uuid4())
        now = datetime.now().isoformat()

        await conn.execute(
            "INSERT INTO dialogs (id, user_id, created_at, updated_at, is_archived) VALUES (?, ?, ?, ?, 0)",
            (dialog_id, user_id, now, now)
        )
        await conn.commit()

        return Dialog(
            id=dialog_id,
            user_id=user_id,
            messages=[],
            created_at=datetime.fromisoformat(now),
            updated_at=datetime.fromisoformat(now),
            is_archived=False
        )

    async def get_dialog(self, dialog_id: str, user_id: str) -> Optional[Dialog]:
        conn = await self._get_connection()

        cursor = await conn.execute(
            "SELECT * FROM dialogs WHERE id = ? AND user_id = ?",
            (dialog_id, user_id)
        )
        row = await cursor.fetchone()

        if not row:
            return None

        messages = await self.get_messages(dialog_id)

        return Dialog(
            id=row["id"],
            user_id=row["user_id"],
            messages=messages,
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
            is_archived=bool(row["is_archived"])
        )

    async def get_active_dialog(self, user_id: str) -> Optional[Dialog]:
        conn = await self._get_connection()

        cursor = await conn.execute(
            "SELECT id FROM dialogs WHERE user_id = ? AND is_archived = 0 ORDER BY updated_at DESC LIMIT 1",
            (user_id,)
        )
        row = await cursor.fetchone()

        if not row:
            return None

        return await self.get_dialog(row["id"], user_id)

    async def get_archived_dialogs(self, user_id: str, limit: int = 50) -> list[Dialog]:
        conn = await self._get_connection()

        cursor = await conn.execute(
            """SELECT * FROM dialogs 
               WHERE user_id = ? AND is_archived = 1 
               ORDER BY updated_at DESC LIMIT ?""",
            (user_id, limit)
        )
        rows = await cursor.fetchall()

        dialogs = []
        for row in rows:
            messages = await self.get_messages(row["id"], limit=3)
            dialogs.append(Dialog(
                id=row["id"],
                user_id=row["user_id"],
                messages=messages,
                created_at=datetime.fromisoformat(row["created_at"]),
                updated_at=datetime.fromisoformat(row["updated_at"]),
                is_archived=True
            ))

        return dialogs

    async def archive_dialog(self, dialog_id: str) -> None:
        conn = await self._get_connection()

        await conn.execute(
            "UPDATE dialogs SET is_archived = 1, updated_at = ? WHERE id = ?",
            (datetime.now().isoformat(), dialog_id)
        )
        await conn.commit()

    async def delete_dialog(self, dialog_id: str, user_id: str) -> bool:
        conn = await self._get_connection()

        cursor = await conn.execute(
            "DELETE FROM dialogs WHERE id = ? AND user_id = ?",
            (dialog_id, user_id)
        )
        await conn.commit()

        return cursor.rowcount > 0

    # --- Сообщения ---

    async def add_message(self, dialog_id: str, message: Message) -> None:
        conn = await self._get_connection()

        message_id = str(uuid.uuid4())

        await conn.execute(
            """INSERT INTO messages (id, dialog_id, role, content, rendered_html, sources, timestamp) 
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                message_id,
                dialog_id,
                message.role.value,
                message.content,
                message.rendered_html,
                json.dumps(message.sources),
                message.timestamp.isoformat()
            )
        )

        await conn.execute(
            "UPDATE dialogs SET updated_at = ? WHERE id = ?",
            (datetime.now().isoformat(), dialog_id)
        )

        await conn.commit()

    async def get_messages(self, dialog_id: str, limit: int = 100) -> list[Message]:
        conn = await self._get_connection()

        cursor = await conn.execute(
            """SELECT * FROM messages 
               WHERE dialog_id = ? 
               ORDER BY timestamp ASC 
               LIMIT ?""",
            (dialog_id, limit)
        )
        rows = await cursor.fetchall()

        messages = []
        for row in rows:
            # Получаем rendered_html, если он есть
            rendered_html = row["rendered_html"] if "rendered_html" in row.keys() else ""

            messages.append(Message(
                role=MessageRole(row["role"]),
                content=row["content"],
                rendered_html=rendered_html or "",
                sources=json.loads(row["sources"]),
                timestamp=datetime.fromisoformat(row["timestamp"])
            ))

        return messages
