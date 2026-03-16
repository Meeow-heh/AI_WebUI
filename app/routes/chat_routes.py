"""
Роуты чата
"""

from fastapi import APIRouter, Request, Depends, HTTPException
from fastapi.responses import HTMLResponse, StreamingResponse, JSONResponse
from typing import Optional
import markdown
import json
import asyncio

from app.templates import get_templates
from app.auth import get_current_user, get_auth_service, UserSession
from app.chat_service import get_chat_service
from app.config import get_config, get_branding_content

router = APIRouter()
templates = get_templates()

# Защита от дублирующихся запросов
_active_streams: set[str] = set()


@router.get("/", response_class=HTMLResponse)
async def chat_page(
        request: Request,
        user: UserSession = Depends(get_current_user)
):
    """Главная страница чата"""
    config = get_config()
    chat_service = get_chat_service()

    dialog = await chat_service.get_or_create_active_dialog(user.username)

    # Проверяем и регенерируем HTML для сообщений если нужно
    dialog = chat_service.ensure_messages_rendered(dialog)

    archived = await chat_service.get_archived_dialogs(user.username, limit=20)

    welcome_md = get_branding_content(config.branding.welcome_chat)
    welcome_html = markdown.markdown(welcome_md) if welcome_md else ""

    header_html = get_branding_content(config.branding.header)
    footer_html = get_branding_content(config.branding.footer)

    return templates.TemplateResponse("chat.html", {
        "request": request,
        "app_name": config.branding.app_name,
        "username": user.username,
        "session_id": user.session_id,
        "dialog": dialog,
        "archived_dialogs": archived,
        "welcome_html": welcome_html,
        "header_html": header_html,
        "footer_html": footer_html,
        "show_welcome": len(dialog.messages) == 0
    })


@router.get("/dialog/{dialog_id}", response_class=HTMLResponse)
async def view_dialog(
        dialog_id: str,
        request: Request,
        user: UserSession = Depends(get_current_user)
):
    """Просмотр архивного диалога"""
    chat_service = get_chat_service()

    dialog = await chat_service.get_dialog_by_id(dialog_id, user.username)

    if not dialog:
        raise HTTPException(status_code=404, detail="Диалог не найден")

    # Проверяем и регенерируем HTML для сообщений если нужно
    dialog = chat_service.ensure_messages_rendered(dialog)

    config = get_config()
    archived = await chat_service.get_archived_dialogs(user.username, limit=20)

    header_html = get_branding_content(config.branding.header)
    footer_html = get_branding_content(config.branding.footer)

    return templates.TemplateResponse("chat.html", {
        "request": request,
        "app_name": config.branding.app_name,
        "username": user.username,
        "session_id": user.session_id,
        "dialog": dialog,
        "archived_dialogs": archived,
        "welcome_html": "",
        "header_html": header_html,
        "footer_html": footer_html,
        "show_welcome": False,
        "is_readonly": dialog.is_archived
    })


@router.get("/api/session/check")
async def check_session(request: Request):
    """Проверяет валидность текущей сессии"""
    session_token = request.cookies.get("session")

    if not session_token:
        return JSONResponse({"valid": False, "reason": "no_session"})

    auth_service = get_auth_service()

    if not auth_service.is_session_active(session_token):
        return JSONResponse({"valid": False, "reason": "session_invalidated"})

    session = auth_service.get_session(session_token)
    if not session:
        return JSONResponse({"valid": False, "reason": "session_expired"})

    return JSONResponse({"valid": True, "session_id": session.session_id})


@router.post("/api/chat/new")
async def new_dialog(
        user: UserSession = Depends(get_current_user)
):
    """Создаёт новый диалог"""
    chat_service = get_chat_service()
    dialog = await chat_service.start_new_dialog(user.username)
    return {"dialog_id": dialog.id}


@router.get("/api/chat/stream")
async def stream_chat(
        message: str,
        request: Request,
        user: UserSession = Depends(get_current_user)
):
    """Streaming endpoint для чата"""
    message = message.strip()
    if not message:
        async def error_gen():
            yield f"data: {json.dumps({'type': 'error', 'content': 'Пустое сообщение'}, ensure_ascii=False)}\n\n"
        return StreamingResponse(error_gen(), media_type="text/event-stream")

    # Защита от дублирующихся запросов
    stream_key = f"{user.username}:{hash(message)}"
    if stream_key in _active_streams:
        async def duplicate_gen():
            yield f"data: {json.dumps({'type': 'error', 'content': 'Запрос уже обрабатывается'}, ensure_ascii=False)}\n\n"
        return StreamingResponse(duplicate_gen(), media_type="text/event-stream")

    chat_service = get_chat_service()

    async def event_generator():
        _active_streams.add(stream_key)
        try:
            async for event in chat_service.send_message_stream(
                    user_id=user.username,
                    jwt_token=user.jwt_token,
                    message_content=message
            ):
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
        finally:
            _active_streams.discard(stream_key)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        }
    )


@router.delete("/api/dialog/{dialog_id}")
async def delete_dialog(
        dialog_id: str,
        user: UserSession = Depends(get_current_user)
):
    """Удаляет диалог"""
    chat_service = get_chat_service()
    storage = chat_service.storage

    success = await storage.delete_dialog(dialog_id, user.username)

    if not success:
        raise HTTPException(status_code=404, detail="Диалог не найден")

    return {"status": "ok"}
