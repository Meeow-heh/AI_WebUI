"""
Jinja2 templates configuration
"""
from fastapi.templating import Jinja2Templates
from functools import lru_cache

@lru_cache()
def get_templates() -> Jinja2Templates:
    """Возвращает singleton экземпляра шаблонов"""
    return Jinja2Templates(directory="templates")
