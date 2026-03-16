/**
 * Herbs Chat - Frontend Application
 */

(function() {
    'use strict';

    // =============================================================================
    // State
    // =============================================================================

    const state = {
        isStreaming: false,
        sessionId: null,
        sessionCheckInterval: null,
        imagePreviewPopup: null  // Добавляем для хранения popup элемента
    };

    // =============================================================================
    // DOM Elements
    // =============================================================================

    const elements = {
        chatForm: document.getElementById('chat-form'),
        userInput: document.getElementById('user-input'),
        messages: document.getElementById('messages'),
        btnSend: document.getElementById('btn-send'),
        btnNewChat: document.getElementById('btn-new-chat'),
        btnToggleSidebar: document.getElementById('btn-toggle-sidebar'),
        sidebar: document.getElementById('sidebar'),
        welcomeChat: document.querySelector('.welcome-chat')
    };

    // =============================================================================
    // Initialize
    // =============================================================================

    function init() {
        // Получаем session_id из data-атрибута
        const sessionIdEl = document.querySelector('[data-session-id]');
        if (sessionIdEl) {
            state.sessionId = sessionIdEl.dataset.sessionId;
        }

        if (elements.chatForm) {
            elements.chatForm.addEventListener('submit', function(e) {
                e.preventDefault();
                e.stopPropagation();
                submitMessage();
            });
        }

        if (elements.btnSend) {
            elements.btnSend.addEventListener('click', function(e) {
                e.preventDefault();
                submitMessage();
            });
        }

        if (elements.userInput) {
            elements.userInput.addEventListener('keydown', handleKeyDown);
            elements.userInput.addEventListener('input', autoResize);
        }

        if (elements.btnNewChat) {
            elements.btnNewChat.addEventListener('click', handleNewChat);
        }

        if (elements.btnToggleSidebar) {
            elements.btnToggleSidebar.addEventListener('click', toggleSidebar);
        }

        document.querySelectorAll('.btn-delete-dialog').forEach(btn => {
            btn.addEventListener('click', handleDeleteDialog);
        });

        scrollToBottom();

        // Запускаем периодическую проверку сессии
        startSessionCheck();

        // Инициализируем popup для изображений
        initImagePreviewPopup();
    }

    // =============================================================================
    // Image Preview Popup
    // =============================================================================

    function initImagePreviewPopup() {
        // Создаём popup элемент
        const popup = document.createElement('div');
        popup.className = 'image-preview-popup';
        popup.innerHTML = '<img src="" alt="Preview">';
        document.body.appendChild(popup);
        state.imagePreviewPopup = popup;

        // Делегирование событий для динамически добавляемых изображений
        document.addEventListener('mouseenter', handleImageMouseEnter, true);
        document.addEventListener('mouseleave', handleImageMouseLeave, true);
        document.addEventListener('mousemove', handleImageMouseMove, true);
    }

    function handleImageMouseEnter(e) {
        if (!e.target.classList.contains('source-image')) return;

        const img = e.target;
        const popup = state.imagePreviewPopup;
        const popupImg = popup.querySelector('img');

        // Устанавливаем src изображения
        popupImg.src = img.src;
        popupImg.alt = img.alt || 'Preview';

        // Показываем popup
        popup.classList.add('visible');

        // Позиционируем popup
        positionPopup(e);
    }

    function handleImageMouseLeave(e) {
        if (!e.target.classList.contains('source-image')) return;

        const popup = state.imagePreviewPopup;
        popup.classList.remove('visible');
    }

    function handleImageMouseMove(e) {
        if (!e.target.classList.contains('source-image')) return;

        positionPopup(e);
    }

    function positionPopup(e) {
        const popup = state.imagePreviewPopup;
        const padding = 20; // Отступ от курсора

        let x = e.clientX + padding;
        let y = e.clientY + padding;

        // Получаем размеры popup после того как изображение загружено
        const popupRect = popup.getBoundingClientRect();
        const viewportWidth = window.innerWidth;
        const viewportHeight = window.innerHeight;

        // Корректируем позицию если popup выходит за границы экрана
        if (x + popupRect.width > viewportWidth - padding) {
            x = e.clientX - popupRect.width - padding;
        }

        if (y + popupRect.height > viewportHeight - padding) {
            y = e.clientY - popupRect.height - padding;
        }

        // Не даём уйти за левый/верхний край
        x = Math.max(padding, x);
        y = Math.max(padding, y);

        popup.style.left = x + 'px';
        popup.style.top = y + 'px';
    }

    // =============================================================================
    // Session Management
    // =============================================================================

    function startSessionCheck() {
        state.sessionCheckInterval = setInterval(checkSession, 30000);
    }

    async function checkSession() {
        try {
            const response = await fetch('/api/session/check');
            const data = await response.json();

            if (!data.valid) {
                showSessionInvalidatedNotice(data.reason);
            }
        } catch (error) {
            console.error('Session check failed:', error);
        }
    }

    function showSessionInvalidatedNotice(reason) {
        if (state.sessionCheckInterval) {
            clearInterval(state.sessionCheckInterval);
        }

        const notice = document.createElement('div');
        notice.className = 'session-notice';
        notice.innerHTML = `
            <div class="session-notice-content">
                <h3>⚠️ Сессия завершена</h3>
                <p>${reason === 'session_invalidated'
                    ? 'Вы вошли в систему с другого устройства или вкладки.'
                    : 'Ваша сессия истекла.'}</p>
                <button class="btn btn-primary" onclick="window.location.href='/login'">
                    Войти заново
                </button>
            </div>
        `;
        document.body.appendChild(notice);

        if (elements.userInput) elements.userInput.disabled = true;
        if (elements.btnSend) elements.btnSend.disabled = true;
    }

    // =============================================================================
    // Event Handlers
    // =============================================================================

    function handleKeyDown(e) {
        if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
            e.preventDefault();
            submitMessage();
        }
        else if (e.key === 'Enter' && !e.shiftKey && window.innerWidth > 768) {
            e.preventDefault();
            submitMessage();
        }
    }

    async function submitMessage() {
        const message = elements.userInput.value.trim();
        if (!message || state.isStreaming) return;

        hideWelcome();
        addMessage('user', `<p>${escapeHtml(message)}</p>`);
        elements.userInput.value = '';
        autoResize.call(elements.userInput);

        setStreaming(true);

        const assistantMessage = addMessage('assistant', '');
        const contentDiv = assistantMessage.querySelector('.message-content');
        contentDiv.innerHTML = '<div class="typing-indicator"><span></span><span></span><span></span></div>';

        try {
            const response = await fetch(
                `/api/chat/stream?message=${encodeURIComponent(message)}`,
                {
                    method: 'GET',
                    credentials: 'same-origin',
                    headers: { 'Accept': 'text/event-stream' }
                }
            );

            if (!response.ok) {
                contentDiv.innerHTML = `<span class="error">Ошибка сервера: ${response.status}</span>`;
                return;
            }

            const reader = response.body.getReader();
            const decoder = new TextDecoder();

            let fullContent = '';
            let hasStarted = false;
            let buffer = '';
            let sourcesData = null;

            while (true) {
                const { value, done } = await reader.read();
                if (done) break;

                buffer += decoder.decode(value, { stream: true });

                const parts = buffer.split('\n');
                buffer = parts.pop() || '';

                for (const line of parts) {
                    if (line.startsWith('data: ')) {
                        try {
                            const data = JSON.parse(line.slice(6));

                            if (data.type === 'content') {
                                if (!hasStarted) {
                                    contentDiv.innerHTML = '';
                                    hasStarted = true;
                                }
                                fullContent += data.content;
                                contentDiv.innerHTML = marked.parse(fullContent);
                                scrollToBottom();
                            }
                            else if (data.type === 'sources') {
                                sourcesData = data.sources;
                            }
                            else if (data.type === 'error') {
                                contentDiv.innerHTML = `<span class="error">${data.content}</span>`;
                            }
                            else if (data.type === 'done') {
                                // Финальный рендер с источниками
                                let finalHtml = marked.parse(fullContent);

                                if (sourcesData && sourcesData.length > 0) {
                                    finalHtml += buildSourcesHtml(sourcesData);
                                }

                                console.log("finalHtml=", finalHtml)
                                contentDiv.innerHTML = finalHtml;
                            }
                        } catch (parseErr) {
                            console.error('SSE parse error:', parseErr);
                        }
                    }
                }
            }
        } catch (error) {
            contentDiv.innerHTML = `<span class="error">Ошибка соединения: ${error.message}</span>`;
        } finally {
            setStreaming(false);
            scrollToBottom();
        }
    }

    function buildSourcesHtml(sources) {
        if (!sources || sources.length === 0) return '';

        let html = '<div class="sources-section"><h4>📚 Изображения и ссылки </h4><div class="sources-list">';

        for (const src of sources) {
            const citations = src.citations.map(n => `[${n}]`).join(', ');
            const name = src.names && src.names.length > 0
                ? src.names.join('; ')
                : src.article_id;

            html += `
                <div class="source-item">
                    <span class="source-citations">${citations}</span>
                    <img src="${src.image}" alt="${name}" class="source-image" title="${name}">
                    <span class="source-name">${name}</span>
                </div>
            `;
        }

        html += '</div></div>';
        return html;
    }

    async function handleNewChat() {
        if (state.isStreaming) return;

        try {
            const response = await fetch('/api/chat/new', { method: 'POST' });
            if (response.ok) {
                window.location.href = '/';
            }
        } catch (error) {
            console.error('Failed to create new chat:', error);
        }
    }

    async function handleDeleteDialog(e) {
        e.preventDefault();
        e.stopPropagation();

        const dialogId = this.dataset.dialogId;
        if (!confirm('Удалить этот диалог?')) return;

        try {
            const response = await fetch(`/api/dialog/${dialogId}`, { method: 'DELETE' });
            if (response.ok) {
                this.closest('.dialog-item').remove();
            }
        } catch (error) {
            console.error('Failed to delete dialog:', error);
        }
    }

    function toggleSidebar() {
        elements.sidebar.classList.toggle('open');
    }

    // =============================================================================
    // UI Helpers
    // =============================================================================

    function addMessage(role, content) {
        const div = document.createElement('div');
        div.className = `message message-${role}`;
        div.innerHTML = `<div class="message-content">${content}</div>`;
        elements.messages.appendChild(div);
        return div;
    }

    function escapeHtml(text) {
        const div = document.createElement('div');
        div.textContent = text;
        return div.innerHTML;
    }

    function setStreaming(isStreaming) {
        state.isStreaming = isStreaming;
        if (elements.btnSend) elements.btnSend.disabled = isStreaming;
        if (elements.userInput) elements.userInput.disabled = isStreaming;

        if (!isStreaming && elements.userInput) {
            elements.userInput.focus();
        }
    }

    function scrollToBottom() {
        if (elements.messages) {
            elements.messages.scrollTop = elements.messages.scrollHeight;
        }
    }

    function autoResize() {
        this.style.height = 'auto';
        this.style.height = Math.min(this.scrollHeight, 200) + 'px';
    }

    function hideWelcome() {
        if (elements.welcomeChat) {
            elements.welcomeChat.style.display = 'none';
        }
    }

    // =============================================================================
    // Start
    // =============================================================================

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }

})();
