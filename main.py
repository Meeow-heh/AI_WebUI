#!/usr/bin/env python3
"""
Herbs Chat - Консультант по лекарственным растениям
Точка входа приложения
"""

import uvicorn
from app import create_app
from app.config import get_config

app = create_app()

if __name__ == "__main__":
    config = get_config()
    uvicorn.run(
        "main:app",
        host=config.server.host,
        port=config.server.port,
        reload=config.server.debug,
    )
