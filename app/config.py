# app/config.py
"""
Конфигурация приложения
"""

from pydantic import BaseModel
from typing import Optional
import yaml
from functools import lru_cache
from pathlib import Path


class ServerConfig(BaseModel):
    host: str = "0.0.0.0"
    port: int = 7000
    debug: bool = False


class OpenWebUITimeout(BaseModel):
    connect: int = 10
    read: int = 120


class OpenWebUIConfig(BaseModel):
    base_url: str = "http://localhost:3000"
    model: str = "Medicinal-plants"
    timeout: OpenWebUITimeout = OpenWebUITimeout()


class ChatConfig(BaseModel):
    max_messages_in_context: int = 50
    max_archived_dialogs: int = 100
    system_prompt: str = ""


class SQLiteConfig(BaseModel):
    path: str = "data/chats.db"


class StorageConfig(BaseModel):
    type: str = "sqlite"
    sqlite: SQLiteConfig = SQLiteConfig()


class PlantsConfig(BaseModel):
    images_dir: str = "static/images/plants"
    source_pattern: str = r"(art_\d+_p\d+)"
    image_extension: str = ".jpg"
    fallback_image: str = "default_plant.jpg"
    name_extension: str = ".txt"


class BrandingConfig(BaseModel):
    app_name: str = "Травник"
    header: str = "branding/header.html"
    footer: str = "branding/footer.html"
    welcome_login: str = "branding/welcome_login.md"
    welcome_chat: str = "branding/welcome_chat.md"


class SessionConfig(BaseModel):
    secret_key: str = "CHANGE-THIS-TO-RANDOM-SECRET-KEY-IN-PRODUCTION"
    lifetime_hours: int = 24


class ResponseFilterConfig(BaseModel):
    """Конфигурация фильтрации placeholder-фраз"""
    enabled: bool = True
    placeholder_phrases: list[str] = [
        "Информация по вашему запросу в базе знаний не найдено."
    ]
    min_content_length: int = 200  # После скольки символов начинаем фильтрацию
    log_filtering: bool = True  # Логировать случаи срабатывания


class AppConfig(BaseModel):
    server: ServerConfig = ServerConfig()
    openwebui: OpenWebUIConfig = OpenWebUIConfig()
    chat: ChatConfig = ChatConfig()
    storage: StorageConfig = StorageConfig()
    plants: PlantsConfig = PlantsConfig()
    branding: BrandingConfig = BrandingConfig()
    session: SessionConfig = SessionConfig()
    response_filter: ResponseFilterConfig = ResponseFilterConfig()


@lru_cache()
def get_config(config_path: str = "config.yaml") -> AppConfig:
    """Загружает и кэширует конфигурацию"""
    path = Path(config_path)

    if path.exists():
        with open(path, 'r', encoding='utf-8') as f:
            data = yaml.safe_load(f)
            return AppConfig(**data) if data else AppConfig()

    return AppConfig()


def get_branding_content(file_path: str) -> str:
    """Загружает содержимое файла брендинга"""
    path = Path(file_path)
    if path.exists():
        with open(path, 'r', encoding='utf-8') as f:
            return f.read()
    return ""
