"""
Herbs Chat Application Factory
"""
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from contextlib import asynccontextmanager
import os
from .config import get_config
from .storage import get_storage
from .routes import auth_routes, chat_routes, plant_routes

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifecycle управление приложением"""
    # Startup
    config = get_config()
    # Создаём директорию для данных
    os.makedirs(os.path.dirname(config.storage.sqlite.path), exist_ok=True)
    # Инициализируем хранилище
    storage = get_storage()
    await storage.init()
    yield
    # Shutdown
    await storage.close()

def create_app() -> FastAPI:
    """Фабрика приложения"""
    config = get_config()
    app = FastAPI(
        title=config.branding.app_name,
        docs_url="/docs" if config.server.debug else None,
        redoc_url=None,
        lifespan=lifespan,
    )
    # Статические файлы
    app.mount("/static", StaticFiles(directory="static"), name="static")
    # Роуты
    app.include_router(auth_routes.router)
    app.include_router(chat_routes.router)
    app.include_router(plant_routes.router)
    return app
