"""
Авторизация через OpenWebUI
"""

from fastapi import Request, HTTPException, Depends
from fastapi.responses import RedirectResponse
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from typing import Optional, Tuple
from dataclasses import dataclass
from datetime import datetime
import httpx
import secrets

from .config import get_config


@dataclass
class UserSession:
    """Данные сессии пользователя"""
    username: str
    jwt_token: str
    created_at: datetime
    session_id: str  # Уникальный ID сессии для контроля единственности


class AuthService:
    """Сервис авторизации"""

    def __init__(self):
        self.config = get_config()
        self.serializer = URLSafeTimedSerializer(self.config.session.secret_key)
        self._sessions: dict[str, UserSession] = {}
        # Маппинг username -> активный session_token (для контроля единственности)
        self._active_sessions: dict[str, str] = {}

    async def login(self, username: str, password: str) -> Tuple[Optional[UserSession], Optional[str]]:
        """
        Авторизация через OpenWebUI API
        Возвращает (session, session_token) при успехе, (None, None) при ошибке
        При успешном логине инвалидирует предыдущие сессии этого пользователя
        """
        url = f"{self.config.openwebui.base_url}/api/v1/auths/signin"

        async with httpx.AsyncClient(timeout=self.config.openwebui.timeout.connect) as client:
            try:
                response = await client.post(
                    url,
                    json={"email": username, "password": password}
                )

                if response.status_code == 200:
                    data = response.json()
                    jwt_token = data.get("token")

                    if jwt_token:
                        # Инвалидируем предыдущую сессию этого пользователя
                        old_token = self._active_sessions.get(username)
                        if old_token:
                            self._sessions.pop(old_token, None)

                        # Создаём новую сессию
                        session_id = secrets.token_hex(16)
                        session = UserSession(
                            username=username,
                            jwt_token=jwt_token,
                            created_at=datetime.now(),
                            session_id=session_id
                        )

                        # Создаём токен сессии
                        session_token = self.serializer.dumps(f"{username}:{session_id}")
                        self._sessions[session_token] = session
                        self._active_sessions[username] = session_token

                        return session, session_token

                return None, None

            except httpx.RequestError:
                return None, None

    def get_session(self, session_token: str) -> Optional[UserSession]:
        """Получает сессию по токену"""
        try:
            # Проверяем подпись и срок действия
            max_age = self.config.session.lifetime_hours * 3600
            payload = self.serializer.loads(session_token, max_age=max_age)

            # Извлекаем username и session_id
            if ":" in payload:
                username, session_id = payload.rsplit(":", 1)
            else:
                username = payload
                session_id = None

            session = self._sessions.get(session_token)
            if session and session.username == username:
                # Проверяем, что это активная сессия для данного пользователя
                if self._active_sessions.get(username) == session_token:
                    return session
                else:
                    # Сессия была инвалидирована (пользователь залогинился в другом месте)
                    self._sessions.pop(session_token, None)
                    return None

        except (BadSignature, SignatureExpired):
            # Удаляем невалидную сессию
            self._sessions.pop(session_token, None)

        return None

    def is_session_active(self, session_token: str) -> bool:
        """Проверяет, является ли сессия активной (не инвалидирована)"""
        session = self._sessions.get(session_token)
        if not session:
            return False
        return self._active_sessions.get(session.username) == session_token

    def logout(self, session_token: str):
        """Удаляет сессию"""
        session = self._sessions.pop(session_token, None)
        if session:
            # Удаляем из активных только если это текущая активная сессия
            if self._active_sessions.get(session.username) == session_token:
                self._active_sessions.pop(session.username, None)


# Глобальный экземпляр сервиса
_auth_service: Optional[AuthService] = None


def get_auth_service() -> AuthService:
    """Возвращает singleton AuthService"""
    global _auth_service
    if _auth_service is None:
        _auth_service = AuthService()
    return _auth_service


async def get_current_user(request: Request) -> UserSession:
    """
    Dependency для получения текущего пользователя
    Редиректит на логин если не авторизован
    """
    session_token = request.cookies.get("session")

    if session_token:
        auth_service = get_auth_service()
        session = auth_service.get_session(session_token)
        if session:
            return session

    # Не авторизован - редирект на логин
    raise HTTPException(
        status_code=303,
        headers={"Location": "/login"}
    )


async def get_optional_user(request: Request) -> Optional[UserSession]:
    """
    Dependency для опционального получения пользователя
    Не редиректит, возвращает None
    """
    session_token = request.cookies.get("session")

    if session_token:
        auth_service = get_auth_service()
        return auth_service.get_session(session_token)

    return None
