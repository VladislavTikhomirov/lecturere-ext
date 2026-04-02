document.addEventListener('DOMContentLoaded', () => {
    const subjectsList = document.getElementById('subjects-list');
    const newSubjectForm = document.getElementById('new-subject-form');
    const documentsHeading = document.getElementById('documents-heading');
    const documentsList = document.getElementById('documents-list');
    const chatWindow = document.getElementById('chat-window');
    const chatForm = document.getElementById('chat-form');
    const chatInput = document.getElementById('chat-input');
    const toggleCache = document.getElementById('toggle-cache');
    const toggleMultiHop = document.getElementById('toggle-multi-hop');

    let selectedSubjectId = null;
    let selectedConversationId = null;

    // ──────────────────── SVG icon helpers ────────────────────
    const ICON_BIN = `<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><path d="M2 4h12"/><path d="M5 4V2.5A.5.5 0 0 1 5.5 2h5a.5.5 0 0 1 .5.5V4"/><path d="M6.5 7v4"/><path d="M9.5 7v4"/><path d="M3 4l.8 9.1a1 1 0 0 0 1 .9h6.4a1 1 0 0 0 1-.9L13 4"/></svg>`;
    const ICON_PEN = `<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><path d="M11.5 2.5a1.4 1.4 0 0 1 2 2L5 13l-3 1 1-3Z"/></svg>`;
    const ICON_PLUS = `<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M8 3v10M3 8h10"/></svg>`;

    // ──────────────────── Markdown rendering ────────────────────

    // Configure marked with highlight.js for code blocks (Dracula theme)
    marked.use(
        markedHighlight.markedHighlight({
            langPrefix: 'hljs language-',
            highlight: function(code, lang) {
                if (lang && hljs.getLanguage(lang)) {
                    return hljs.highlight(code, { language: lang }).value;
                }
                return hljs.highlightAuto(code).value;
            },
        })
    );
    marked.setOptions({
        breaks: true,
        gfm: true,
    });

    /**
     * Render a markdown string into safe HTML and apply syntax highlighting.
     * Used for bot messages so headings, lists, code blocks, math, etc. display properly.
     */
    function renderMarkdown(text) {
        return marked.parse(text);
    }

    /**
     * Apply rendering to an element — sets innerHTML and highlights any code blocks.
     */
    function applyMarkdownToElement(el, text) {
        el.innerHTML = renderMarkdown(text);
        el.querySelectorAll('pre code').forEach(block => {
            hljs.highlightElement(block);
        });
    }

    // ──────────────────── Utilities ────────────────────
    function scrollToBottom() {
        chatWindow.scrollTop = chatWindow.scrollHeight;
    }

    function getFileExtension(filename) {
        const ext = filename.split('.').pop().toLowerCase();
        return ext || '?';
    }

    // ──────────────────── Inline rename helper ────────────────────
    function startInlineRename(labelEl, currentName, onSave) {
        const input = document.createElement('input');
        input.type = 'text';
        input.value = currentName;
        input.classList.add('inline-rename');
        labelEl.replaceWith(input);
        input.focus();
        input.select();

        function commit() {
            const newName = input.value.trim();
            if (newName && newName !== currentName) {
                onSave(newName);
            }
            const span = document.createElement('span');
            span.classList.add('item-label');
            span.textContent = newName || currentName;
            input.replaceWith(span);
            // Re-bind double-click
            span.addEventListener('dblclick', (e) => {
                e.stopPropagation();
                startInlineRename(span, span.textContent, onSave);
            });
        }
        input.addEventListener('blur', commit);
        input.addEventListener('keydown', (e) => {
            if (e.key === 'Enter') { e.preventDefault(); input.blur(); }
            if (e.key === 'Escape') { input.value = currentName; input.blur(); }
        });
    }

    // ──────────────────── Subjects ────────────────────

    async function loadSubjects() {
        const response = await fetch('/api/subjects', { credentials: 'include' });
        if (!response.ok) { alert('Failed to load subjects.'); return; }

        const { data } = await response.json();
        subjectsList.innerHTML = '';
        data.forEach(subject => {
            const wrapper = document.createElement('div');
            wrapper.classList.add('subject-wrapper');
            wrapper.dataset.subjectId = subject.id;

            // ─ Subject row ─
            const row = document.createElement('div');
            row.classList.add('subject-item');

            const label = document.createElement('span');
            label.classList.add('item-label');
            label.textContent = subject.name;

            const actions = document.createElement('span');
            actions.classList.add('item-actions');

            const renameBtn = document.createElement('button');
            renameBtn.classList.add('icon-btn');
            renameBtn.innerHTML = ICON_PEN;
            renameBtn.title = 'Rename';
            renameBtn.addEventListener('click', (e) => {
                e.stopPropagation();
                startInlineRename(label, subject.name, async (newName) => {
                    await fetch(`/api/subjects/${subject.id}`, {
                        method: 'PUT', credentials: 'include',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ name: newName }),
                    });
                    subject.name = newName;
                });
            });

            const deleteBtn = document.createElement('button');
            deleteBtn.classList.add('icon-btn', 'icon-btn-danger');
            deleteBtn.innerHTML = ICON_BIN;
            deleteBtn.title = 'Delete';
            deleteBtn.addEventListener('click', async (e) => {
                e.stopPropagation();
                if (!confirm(`Delete "${subject.name}" and all its conversations?`)) return;
                await fetch(`/api/subjects/${subject.id}`, { method: 'DELETE', credentials: 'include' });
                if (selectedSubjectId === subject.id) {
                    selectedSubjectId = null;
                    selectedConversationId = null;
                    chatWindow.innerHTML = '';
                    documentsList.innerHTML = '';
                }
                loadSubjects();
            });

            actions.appendChild(renameBtn);
            actions.appendChild(deleteBtn);
            row.appendChild(label);
            row.appendChild(actions);

            // Click row to expand/collapse conversations
            row.addEventListener('click', () => {
                const wasActive = wrapper.classList.contains('expanded');
                // Collapse all other subjects
                document.querySelectorAll('.subject-wrapper.expanded').forEach(w => {
                    if (w !== wrapper) w.classList.remove('expanded');
                });
                wrapper.classList.toggle('expanded', !wasActive);
                if (!wasActive) {
                    selectedSubjectId = subject.id;
                    loadConversations(subject.id, wrapper);
                }
            });

            // ─ Conversations container ─
            const convsContainer = document.createElement('div');
            convsContainer.classList.add('conversations-list');

            wrapper.appendChild(row);
            wrapper.appendChild(convsContainer);
            subjectsList.appendChild(wrapper);
        });
    }

    // ──────────────────── Conversations ────────────────────

    async function loadConversations(subjectId, wrapperEl) {
        const convsContainer = wrapperEl.querySelector('.conversations-list');
        const response = await fetch(`/api/subjects/${subjectId}/conversations`, { credentials: 'include' });
        if (!response.ok) return;

        const { data } = await response.json();
        convsContainer.innerHTML = '';

        data.forEach(conv => {
            convsContainer.appendChild(buildConversationRow(subjectId, conv));
        });

        // "New conversation" button
        const addBtn = document.createElement('button');
        addBtn.classList.add('new-conv-btn');
        addBtn.innerHTML = `${ICON_PLUS}<span>New conversation</span>`;
        addBtn.addEventListener('click', async (e) => {
            e.stopPropagation();
            const res = await fetch(`/api/subjects/${subjectId}/conversations`, {
                method: 'POST', credentials: 'include',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ name: 'New Conversation' }),
            });
            if (res.ok) loadConversations(subjectId, wrapperEl);
        });
        convsContainer.appendChild(addBtn);
    }

    function buildConversationRow(subjectId, conv) {
        const row = document.createElement('div');
        row.classList.add('conv-item');
        if (conv.id === selectedConversationId) row.classList.add('active');

        const label = document.createElement('span');
        label.classList.add('item-label');
        label.textContent = conv.name;

        const actions = document.createElement('span');
        actions.classList.add('item-actions');

        const renameBtn = document.createElement('button');
        renameBtn.classList.add('icon-btn');
        renameBtn.innerHTML = ICON_PEN;
        renameBtn.title = 'Rename';
        renameBtn.addEventListener('click', (e) => {
            e.stopPropagation();
            startInlineRename(label, conv.name, async (newName) => {
                await fetch(`/api/subjects/${subjectId}/conversations/${conv.id}`, {
                    method: 'PUT', credentials: 'include',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ name: newName }),
                });
                conv.name = newName;
            });
        });

        const deleteBtn = document.createElement('button');
        deleteBtn.classList.add('icon-btn', 'icon-btn-danger');
        deleteBtn.innerHTML = ICON_BIN;
        deleteBtn.title = 'Delete';
        deleteBtn.addEventListener('click', async (e) => {
            e.stopPropagation();
            if (!confirm(`Delete "${conv.name}"?`)) return;
            await fetch(`/api/subjects/${subjectId}/conversations/${conv.id}`, {
                method: 'DELETE', credentials: 'include',
            });
            if (selectedConversationId === conv.id) {
                selectedConversationId = null;
                chatWindow.innerHTML = '';
                documentsList.innerHTML = '';
            }
            const wrapper = document.querySelector(`.subject-wrapper[data-subject-id="${subjectId}"]`);
            if (wrapper) loadConversations(subjectId, wrapper);
        });

        actions.appendChild(renameBtn);
        actions.appendChild(deleteBtn);

        row.appendChild(label);
        row.appendChild(actions);

        // Click to activate conversation
        row.addEventListener('click', () => {
            switchConversation(subjectId, conv.id);
            // Highlight active
            document.querySelectorAll('.conv-item.active').forEach(el => el.classList.remove('active'));
            row.classList.add('active');
        });

        return row;
    }

    // ──────────────────── Switch conversation ────────────────────

    function switchConversation(subjectId, convId) {
        selectedSubjectId = subjectId;
        selectedConversationId = convId;
        chatWindow.innerHTML = '';
        documentsList.innerHTML = '';
        documentsHeading.textContent = 'Documents';
        loadConversationDocuments(subjectId, convId);
        loadConversationChatHistory(subjectId, convId);
    }

    // ──────────────────── Documents ────────────────────

    async function loadConversationDocuments(subjectId, convId) {
        documentsList.innerHTML = '';

        // Load documents
        const docRes = await fetch(`/api/subjects/${subjectId}/conversations/${convId}/documents`, { credentials: 'include' });
        if (docRes.ok) {
            const { data } = await docRes.json();
            data.forEach(doc => {
                const link = document.createElement('a');
                link.classList.add('document-item');
                link.href = `/api/subjects/${subjectId}/documents/${doc.id}/file`;
                link.target = '_blank';
                link.title = doc.file_name;

                const icon = document.createElement('div');
                icon.classList.add('doc-icon');
                icon.textContent = getFileExtension(doc.file_name);

                const name = document.createElement('span');
                name.classList.add('doc-name');
                name.textContent = doc.file_name;

                link.appendChild(icon);
                link.appendChild(name);
                documentsList.appendChild(link);
            });
        }

        // Load photos
        const photoRes = await fetch(`/api/subjects/${subjectId}/conversations/${convId}/photos`, { credentials: 'include' });
        if (photoRes.ok) {
            const { data } = await photoRes.json();
            data.forEach(photo => {
                const link = document.createElement('a');
                link.classList.add('document-item', 'photo-item');
                link.href = `/api/subjects/${subjectId}/photos/${photo.id}/file`;
                link.target = '_blank';
                link.title = photo.original_filename;

                const thumb = document.createElement('img');
                thumb.classList.add('photo-thumb');
                thumb.src = `/api/subjects/${subjectId}/photos/${photo.id}/thumbnail`;
                thumb.alt = photo.original_filename;

                const name = document.createElement('span');
                name.classList.add('doc-name');
                name.textContent = photo.original_filename;

                link.appendChild(thumb);
                link.appendChild(name);
                documentsList.appendChild(link);
            });
        }
    }

    // ──────────────────── Chat history ────────────────────

    async function loadConversationChatHistory(subjectId, convId) {
        const response = await fetch(`/api/subjects/${subjectId}/conversations/${convId}/chathistory`, { credentials: 'include' });
        if (!response.ok) return;

        const { data } = await response.json();
        chatWindow.innerHTML = '';
        data.forEach(message => {
            const el = document.createElement('div');
            el.classList.add('chat-message', `${message.sender}-message`);
            if (message.sender === 'bot') {
                applyMarkdownToElement(el, message.message);
            } else {
                el.textContent = message.message;
            }
            chatWindow.appendChild(el);
        });
        scrollToBottom();
    }

    // ──────────────────── Save chat message ────────────────────

    async function saveChatMessage(subjectId, convId, message, sender) {
        await fetch(`/api/subjects/${subjectId}/conversations/${convId}/chathistory`, {
            method: 'POST', credentials: 'include',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ message, sender }),
        });
    }

    // ──────────────────── Create subject ────────────────────

    newSubjectForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        const formData = new FormData(newSubjectForm);
        const data = Object.fromEntries(formData.entries());

        const response = await fetch('/api/subjects', {
            method: 'POST', credentials: 'include',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data),
        });

        if (response.ok) {
            newSubjectForm.reset();
            loadSubjects();
        } else {
            const error = await response.json();
            alert(error.error);
        }
    });

    // ──────────────────── Add menu (+ button) ────────────────────

    const addBtn = document.getElementById('add-btn');
    const addMenu = document.getElementById('add-menu');
    const attachFileBtn = document.getElementById('attach-file-btn');
    const photoBtn = document.getElementById('photo-btn');
    const fileInputHidden = document.getElementById('file-input-hidden');
    const photoInputHidden = document.getElementById('photo-input-hidden');
    const attachedFilesContainer = document.getElementById('attached-files');

    let pendingFiles = [];  // document files staged for upload
    let pendingPhotos = []; // photo files staged for upload

    addBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        addMenu.classList.toggle('visible');
    });

    // Close menu on outside click
    document.addEventListener('click', () => addMenu.classList.remove('visible'));
    addMenu.addEventListener('click', (e) => e.stopPropagation());

    // Attach file button opens file picker
    attachFileBtn.addEventListener('click', () => {
        if (!selectedSubjectId || !selectedConversationId) {
            alert('Please select a conversation first.');
            return;
        }
        fileInputHidden.click();
        addMenu.classList.remove('visible');
    });

    // Photo button opens image picker
    photoBtn.addEventListener('click', () => {
        if (!selectedSubjectId || !selectedConversationId) {
            alert('Please select a conversation first.');
            return;
        }
        photoInputHidden.click();
        addMenu.classList.remove('visible');
    });

    // When document file is picked, stage it
    fileInputHidden.addEventListener('change', () => {
        const file = fileInputHidden.files[0];
        if (!file) return;
        pendingFiles.push(file);
        renderAttachedItems();
        fileInputHidden.value = '';
    });

    // When photo is picked, stage it
    photoInputHidden.addEventListener('change', () => {
        const file = photoInputHidden.files[0];
        if (!file) return;
        pendingPhotos.push(file);
        renderAttachedItems();
        photoInputHidden.value = '';
    });

    function renderAttachedItems() {
        attachedFilesContainer.innerHTML = '';

        // Render document chips
        pendingFiles.forEach((file, i) => {
            const chip = document.createElement('div');
            chip.classList.add('attached-file-chip');
            chip.innerHTML = `
                <div class="chip-icon">${getFileExtension(file.name)}</div>
                <span class="chip-name">${file.name}</span>
                <button type="button" class="chip-remove" title="Remove">&times;</button>
            `;
            chip.querySelector('.chip-remove').addEventListener('click', () => {
                pendingFiles.splice(i, 1);
                renderAttachedItems();
            });
            attachedFilesContainer.appendChild(chip);
        });

        // Render photo chips with image preview
        pendingPhotos.forEach((file, i) => {
            const chip = document.createElement('div');
            chip.classList.add('attached-file-chip', 'photo-chip');

            const preview = document.createElement('img');
            preview.classList.add('chip-preview');
            preview.src = URL.createObjectURL(file);
            preview.onload = () => URL.revokeObjectURL(preview.src);

            const name = document.createElement('span');
            name.classList.add('chip-name');
            name.textContent = file.name;

            const removeBtn = document.createElement('button');
            removeBtn.type = 'button';
            removeBtn.classList.add('chip-remove');
            removeBtn.title = 'Remove';
            removeBtn.innerHTML = '&times;';
            removeBtn.addEventListener('click', () => {
                pendingPhotos.splice(i, 1);
                renderAttachedItems();
            });

            chip.appendChild(preview);
            chip.appendChild(name);
            chip.appendChild(removeBtn);
            attachedFilesContainer.appendChild(chip);
        });
    }

    // Upload all pending document files
    async function uploadPendingFiles() {
        if (!pendingFiles.length) return;

        const filesToUpload = [...pendingFiles];
        pendingFiles = [];

        for (const file of filesToUpload) {
            const formData = new FormData();
            formData.append('document', file);

            const placeholder = document.createElement('div');
            placeholder.classList.add('document-item', 'document-uploading');
            placeholder.innerHTML = `<span class="upload-spinner"></span><span>${file.name}</span>`;
            documentsList.appendChild(placeholder);

            try {
                const response = await fetch(`/api/subjects/${selectedSubjectId}/conversations/${selectedConversationId}/documents`, {
                    method: 'POST', credentials: 'include',
                    body: formData,
                });
                if (!response.ok) {
                    const error = await response.json();
                    alert(error.error);
                }
            } catch (err) {
                alert('Upload failed. Make sure both servers are running.');
            }
        }
    }

    // Upload all pending photos — returns array of photo IDs
    async function uploadPendingPhotos() {
        if (!pendingPhotos.length) return [];

        const photosToUpload = [...pendingPhotos];
        pendingPhotos = [];
        const uploadedIds = [];

        for (const file of photosToUpload) {
            const formData = new FormData();
            formData.append('photo', file);

            const placeholder = document.createElement('div');
            placeholder.classList.add('document-item', 'document-uploading');
            placeholder.innerHTML = `<span class="upload-spinner"></span><span>${file.name}</span>`;
            documentsList.appendChild(placeholder);

            try {
                const response = await fetch(`/api/subjects/${selectedSubjectId}/conversations/${selectedConversationId}/photos`, {
                    method: 'POST', credentials: 'include',
                    body: formData,
                });
                if (response.ok) {
                    const result = await response.json();
                    if (result.data && result.data.id) uploadedIds.push(result.data.id);
                } else {
                    const error = await response.json();
                    alert(error.error || 'Photo upload failed.');
                }
            } catch (err) {
                alert('Photo upload failed. Make sure both servers are running.');
            }
        }

        return uploadedIds;
    }

    // Upload all pending items and refresh sidebar — returns uploaded photo IDs
    async function uploadAllPending() {
        const hasFiles = pendingFiles.length > 0;
        const hasPhotos = pendingPhotos.length > 0;
        if (!hasFiles && !hasPhotos) return [];

        // Show greyed-out chips during upload
        attachedFilesContainer.querySelectorAll('.attached-file-chip').forEach(chip => {
            chip.classList.add('chip-uploading');
            const removeBtn = chip.querySelector('.chip-remove');
            if (removeBtn) removeBtn.remove();
        });

        await uploadPendingFiles();
        const photoIds = await uploadPendingPhotos();

        attachedFilesContainer.innerHTML = '';
        if (selectedConversationId) {
            loadConversationDocuments(selectedSubjectId, selectedConversationId);
        }

        return photoIds;
    }

    // ──────────────────── Feedback ────────────────────

    function addFeedbackButtons(botMessageEl, subjectId, queryText, responseText) {
        const feedbackRow = document.createElement('div');
        feedbackRow.classList.add('feedback-row');
        feedbackRow.innerHTML = `
            <button class="feedback-btn" data-rating="1" title="Thumbs up">&#128077;</button>
            <button class="feedback-btn" data-rating="0" title="Thumbs down">&#128078;</button>
        `;
        feedbackRow.querySelectorAll('.feedback-btn').forEach(btn => {
            btn.addEventListener('click', async () => {
                const rating = parseInt(btn.dataset.rating);
                await fetch(`/api/subjects/${subjectId}/feedback`, {
                    method: 'POST', credentials: 'include',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ query_text: queryText, response_text: responseText, rating }),
                });
                feedbackRow.innerHTML = '<span class="feedback-thanks">Thanks for your feedback!</span>';
            });
        });
        botMessageEl.appendChild(feedbackRow);
    }

    // ──────────────────── Thinking indicator ────────────────────

    function createThinkingContainer() {
        const container = document.createElement('div');
        container.classList.add('thinking-container');

        const toggle = document.createElement('button');
        toggle.classList.add('thinking-toggle');
        toggle.innerHTML = '<span class="thinking-dot"></span><span class="thinking-dot"></span><span class="thinking-dot"></span><span class="thinking-label">Thinking...</span><span class="thinking-arrow">&#9662;</span>';
        toggle.addEventListener('click', () => {
            container.classList.toggle('expanded');
            const arrow = toggle.querySelector('.thinking-arrow');
            arrow.innerHTML = container.classList.contains('expanded') ? '&#9652;' : '&#9662;';
        });

        const log = document.createElement('div');
        log.classList.add('thinking-log');

        container.appendChild(toggle);
        container.appendChild(log);
        return { container, log, toggle };
    }

    function addThinkingStep(log, text) {
        const step = document.createElement('div');
        step.classList.add('thinking-step');
        step.textContent = text;
        log.appendChild(step);
        scrollToBottom();
    }

    function finishThinking(toggle) {
        const label = toggle.querySelector('.thinking-label');
        label.textContent = 'Show reasoning';
        toggle.querySelectorAll('.thinking-dot').forEach(d => d.classList.add('done'));
    }

    // ──────────────────── Chat form submission ────────────────────

    chatForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        if (!selectedSubjectId || !selectedConversationId) {
            alert('Please select a conversation to start chatting.');
            return;
        }

        const message = chatInput.value;
        chatInput.value = '';

        // Upload any attached files/photos first — get back photo IDs
        const photoIds = await uploadAllPending();

        const userMessage = document.createElement('div');
        userMessage.classList.add('chat-message', 'user-message');
        userMessage.textContent = message;
        chatWindow.appendChild(userMessage);
        scrollToBottom();

        saveChatMessage(selectedSubjectId, selectedConversationId, message, 'user');

        const queryBody = {
            query: message,
            enable_semantic_cache: toggleCache.checked,
            enable_multi_hop: toggleMultiHop.checked,
        };
        if (photoIds.length > 0) {
            queryBody.photo_ids = photoIds;
        }

        const response = await fetch(`/api/subjects/${selectedSubjectId}/query/optimized`, {
            method: 'POST', credentials: 'include',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(queryBody),
        });

        if (response.ok) {
            const reader = response.body.getReader();
            const decoder = new TextDecoder();

            const { container: thinkingContainer, log: thinkingLog, toggle: thinkingToggle } = createThinkingContainer();
            chatWindow.appendChild(thinkingContainer);

            const botMessage = document.createElement('div');
            botMessage.classList.add('chat-message', 'bot-message');
            botMessage.style.display = 'none';
            chatWindow.appendChild(botMessage);

            const botTextSpan = document.createElement('span');
            botTextSpan.classList.add('bot-text');
            botMessage.appendChild(botTextSpan);

            let botResponse = '';
            let hasThinkingSteps = false;
            let thinkingDone = false;
            let renderTimer = null;

            // Throttled markdown render — avoids re-parsing on every single chunk
            function scheduleRender() {
                if (renderTimer) return;
                renderTimer = setTimeout(() => {
                    renderTimer = null;
                    applyMarkdownToElement(botTextSpan, botResponse);
                    scrollToBottom();
                }, 80);
            }

            function finishBotMessage() {
                if (renderTimer) { clearTimeout(renderTimer); renderTimer = null; }
                if (hasThinkingSteps && !thinkingDone) { finishThinking(thinkingToggle); thinkingDone = true; }
                if (!hasThinkingSteps) thinkingContainer.remove();
                if (botResponse.trim()) {
                    // Final render with full highlighting
                    applyMarkdownToElement(botTextSpan, botResponse);
                    saveChatMessage(selectedSubjectId, selectedConversationId, botResponse, 'bot');
                    addFeedbackButtons(botMessage, selectedSubjectId, message, botResponse);
                }
                scrollToBottom();
            }

            reader.read().then(function processText({ done, value }) {
                if (done) { finishBotMessage(); return; }
                const raw = decoder.decode(value, { stream: true });
                const lines = raw.split('\n');
                for (const line of lines) {
                    if (line.startsWith('data: ')) {
                        const data = line.slice(6);
                        if (data === '[DONE]') { finishBotMessage(); return; }
                        if (data.startsWith('STATUS: ')) {
                            hasThinkingSteps = true;
                            addThinkingStep(thinkingLog, data.slice(8).trim());
                        } else {
                            if (!thinkingDone && hasThinkingSteps) { finishThinking(thinkingToggle); thinkingDone = true; }
                            botMessage.style.display = '';
                            botResponse += data;
                            scheduleRender();
                        }
                    }
                }
                return reader.read().then(processText);
            });
        } else {
            const error = await response.json();
            alert(error.error);
        }
    });

    // ──────────────────── Init ────────────────────
    loadSubjects();
});
