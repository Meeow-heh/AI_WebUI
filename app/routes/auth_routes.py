"""
Роуты авторизации
"""

from fastapi import APIRouter, Request, Form, Depends
from fastapi.responses import HTMLResponse, RedirectResponse
from typing import Optional
import markdown

from app.templates import get_templates
from app.auth import get_auth_service, get_optional_user, UserSession
from app.config import get_config, get_branding_content

router = APIRouter()
templates = get_templates()


@router.get("/login", response_class=HTMLResponse)
async def login_page(
        request: Request,
        error: Optional[str] = None,
        user: Optional[UserSession] = Depends(get_optional_user)
):
    """Страница входа"""
    # Если уже авторизован - редирект в чат
    if user:
        return RedirectResponse(url="/", status_code=303)

    config = get_config()

    # Загружаем брендинг
    welcome_md = get_branding_content(config.branding.welcome_login)
    welcome_html = markdown.markdown(welcome_md) if welcome_md else ""

    header_html = get_branding_content(config.branding.header)
    footer_html = get_branding_content(config.branding.footer)

    return templates.TemplateResponse("login.html", {
        "request": request,
        "app_name": config.branding.app_name,
        "welcome_html": welcome_html,
        "header_html": header_html,
        "footer_html": footer_html,
        "error": error
    })


@router.post("/login")
async def login_submit(
        request: Request,
        username: str = Form(...),
        password: str = Form(...)
):
    """Обработка формы входа"""
    auth_service = get_auth_service()

    session, session_token = await auth_service.login(username, password)

    if session:
        response = RedirectResponse(url="/", status_code=303)
        response.set_cookie(
            key="session",
            value=session_token,
            httponly=True,
            samesite="lax",
            max_age=get_config().session.lifetime_hours * 3600
        )
        return response

    # Ошибка авторизации
    return RedirectResponse(
        url="/login?error=invalid_credentials",
        status_code=303
    )


@router.get("/logout")
async def logout(request: Request):
    """Выход из системы"""
    session_token = request.cookies.get("session")

    if session_token:
        auth_service = get_auth_service()
        auth_service.logout(session_token)

    response = RedirectResponse(url="/login", status_code=303)
    response.delete_cookie("session")
    return response
