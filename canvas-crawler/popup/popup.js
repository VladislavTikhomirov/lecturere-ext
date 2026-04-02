// --- UI Elements ---
const loginView = document.getElementById("login-view");
const subjectView = document.getElementById("subject-view");
const conversationView = document.getElementById("conversation-view");
const mainView = document.getElementById("main-view");

const loginBtn = document.getElementById("loginBtn");
const newAccountLink = document.getElementById("newAccountLink");
const forgotPasswordLink = document.getElementById("forgotPasswordLink");

const popupSubjectsList = document.getElementById("popup-subjects-list");
const backToSubjectsBtn = document.getElementById("back-to-subjects");
const convSubjectName = document.getElementById("conv-subject-name");
const popupConvsList = document.getElementById("popup-conversations-list");
const newConvBtn = document.getElementById("new-conv-btn");

const backToConvsBtn = document.getElementById("back-to-conversations");
const activeConvName = document.getElementById("active-conv-name");

const chatWindow = document.getElementById("chat-window");
const queryInput = document.getElementById("queryInput");
const queryBtn = document.getElementById("queryBtn");

// + menu elements
const addBtn = document.getElementById("add-btn");
const addMenu = document.getElementById("add-menu");
const attachFileMenuBtn = document.getElementById("attach-file-menu-btn");
const photoMenuBtn = document.getElementById("photo-menu-btn");
const crawlMenuBtn = document.getElementById("crawl-menu-btn");
const fileInputHidden = document.getElementById("file-input-hidden");
const photoInputHidden = document.getElementById("photo-input-hidden");
const attachedFilesContainer = document.getElementById("attached-files");

// State
let selectedSubject = null;
let selectedConversation = null;
let pendingFiles = [];
let pendingPhotos = [];

// --- View switching ---
function showLoginView() {
    loginView.style.display = "block";
    subjectView.style.display = "none";
    conversationView.style.display = "none";
    mainView.style.display = "none";
}

function showSubjectView() {
    loginView.style.display = "none";
    subjectView.style.display = "block";
    conversationView.style.display = "none";
    mainView.style.display = "none";
    loadSubjects();
}

function showConversationView() {
    loginView.style.display = "none";
    subjectView.style.display = "none";
    conversationView.style.display = "block";
    mainView.style.display = "none";
    convSubjectName.textContent = selectedSubject.name;
    loadConversations();
}

function showMainView() {
    loginView.style.display = "none";
    subjectView.style.display = "none";
    conversationView.style.display = "none";
    mainView.style.display = "block";
    activeConvName.textContent = selectedConversation.name;
    chatWindow.innerHTML = "";
    pendingFiles = [];
    pendingPhotos = [];
    renderAttachedItems();
    loadChatHistory();
}

// --- Helpers ---
function scrollToBottom() {
    chatWindow.scrollTop = chatWindow.scrollHeight;
}

function appendUserMessage(text) {
    const el = document.createElement('div');
    el.classList.add('chat-message', 'user-message');
    el.textContent = text;
    chatWindow.appendChild(el);
    scrollToBottom();
}

function appendBotMessage(text) {
    const el = document.createElement('div');
    el.classList.add('chat-message', 'bot-message');
    el.textContent = text;
    chatWindow.appendChild(el);
    scrollToBottom();
    return el;
}

function createStreamingBotMessage() {
    const el = document.createElement('div');
    el.classList.add('chat-message', 'bot-message');
    chatWindow.appendChild(el);
    scrollToBottom();
    return el;
}

// --- Session Handling ---
function handleSessionExpired() {
    chrome.storage.local.remove(['selectedSubject', 'selectedConversation'], () => {
        alert("Your session has expired. Please log in again.");
        showLoginView();
    });
}

// --- Initial Check ---
async function initialize() {
    try {
        const response = await fetch("http://localhost:3000/api/session", {
            credentials: 'include'
        });

        if (response.ok) {
            chrome.storage.local.get(['selectedSubject', 'selectedConversation'], function(result) {
                if (result.selectedSubject && result.selectedConversation) {
                    selectedSubject = result.selectedSubject;
                    selectedConversation = result.selectedConversation;
                    showMainView();
                } else if (result.selectedSubject) {
                    selectedSubject = result.selectedSubject;
                    showConversationView();
                } else {
                    showSubjectView();
                }
            });
        } else {
            showLoginView();
        }
    } catch (error) {
        console.error("Error checking session:", error);
        alert("Could not connect to the server. Please ensure it is running.");
        showLoginView();
    }
}

initialize();

// --- Authentication ---
loginBtn.addEventListener("click", async () => {
    const email = document.getElementById('email').value;
    const password = document.getElementById('password').value;

    try {
        const response = await fetch("http://localhost:3000/login", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            credentials: 'include',
            body: JSON.stringify({ email, password }),
        });

        if (response.ok) {
            showSubjectView();
        } else {
            const error = await response.json();
            alert(error.error);
        }
    } catch (error) {
        alert("Error logging in. Make sure the website server is running.");
        console.error("Error:", error);
    }
});

newAccountLink.addEventListener("click", (e) => {
    e.preventDefault();
    chrome.tabs.create({ url: "http://localhost:3000/register" });
});

forgotPasswordLink.addEventListener("click", (e) => {
    e.preventDefault();
    chrome.tabs.create({ url: "http://localhost:3000/forgot-password" });
});

// --- Subject Handling ---
async function loadSubjects() {
    try {
        const response = await fetch("http://localhost:3000/api/subjects", {
            credentials: 'include'
        });

        if (response.ok) {
            const { data } = await response.json();
            popupSubjectsList.innerHTML = '';
            data.forEach(subject => {
                const subjectElement = document.createElement('div');
                subjectElement.classList.add('popup-subject-item');
                subjectElement.textContent = subject.name;
                subjectElement.addEventListener('click', () => {
                    selectedSubject = subject;
                    selectedConversation = null;
                    chrome.storage.local.set({ selectedSubject: subject });
                    chrome.storage.local.remove('selectedConversation');
                    showConversationView();
                });
                popupSubjectsList.appendChild(subjectElement);
            });
        } else if (response.status === 401 || response.status === 403) {
            handleSessionExpired();
        } else {
            alert('Failed to load subjects.');
        }
    } catch (error) {
        alert("Error loading subjects. Is the server running?");
        console.error("Error:", error);
    }
}

backToSubjectsBtn.addEventListener("click", () => {
    selectedSubject = null;
    selectedConversation = null;
    chrome.storage.local.remove(['selectedSubject', 'selectedConversation']);
    showSubjectView();
});

// --- Conversation Handling ---
async function loadConversations() {
    try {
        const response = await fetch(`http://localhost:3000/api/subjects/${selectedSubject.id}/conversations`, {
            credentials: 'include'
        });

        if (response.ok) {
            const { data } = await response.json();
            popupConvsList.innerHTML = '';
            data.forEach(conv => {
                const el = document.createElement('div');
                el.classList.add('popup-conv-item');
                el.textContent = conv.name;
                el.addEventListener('click', () => {
                    selectedConversation = conv;
                    chrome.storage.local.set({ selectedConversation: conv });
                    showMainView();
                });
                popupConvsList.appendChild(el);
            });

            if (data.length === 0) {
                const empty = document.createElement('div');
                empty.classList.add('popup-empty');
                empty.textContent = 'No conversations yet.';
                popupConvsList.appendChild(empty);
            }
        } else if (response.status === 401 || response.status === 403) {
            handleSessionExpired();
        }
    } catch (error) {
        console.error("Error loading conversations:", error);
    }
}

newConvBtn.addEventListener("click", async () => {
    if (!selectedSubject) return;
    try {
        const response = await fetch(`http://localhost:3000/api/subjects/${selectedSubject.id}/conversations`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            credentials: 'include',
            body: JSON.stringify({ name: "New Conversation" }),
        });
        if (response.ok) {
            loadConversations();
        }
    } catch (error) {
        console.error("Error creating conversation:", error);
    }
});

backToConvsBtn.addEventListener("click", () => {
    selectedConversation = null;
    chrome.storage.local.remove('selectedConversation');
    showConversationView();
});

// --- Chat history ---
async function loadChatHistory() {
    if (!selectedSubject || !selectedConversation) return;
    try {
        const response = await fetch(
            `http://localhost:3000/api/subjects/${selectedSubject.id}/conversations/${selectedConversation.id}/chathistory`,
            { credentials: 'include' }
        );
        if (!response.ok) return;
        const { data } = await response.json();
        chatWindow.innerHTML = '';
        data.forEach(msg => {
            const el = document.createElement('div');
            el.classList.add('chat-message', `${msg.sender}-message`);
            el.textContent = msg.message;
            chatWindow.appendChild(el);
        });
        scrollToBottom();
    } catch (err) {
        console.error("Error loading chat history:", err);
    }
}

async function saveChatMessage(message, sender) {
    if (!selectedSubject || !selectedConversation) return;
    await fetch(
        `http://localhost:3000/api/subjects/${selectedSubject.id}/conversations/${selectedConversation.id}/chathistory`,
        {
            method: 'POST', credentials: 'include',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ message, sender }),
        }
    );
}

// --- Utility ---
function getFileExtension(filename) {
    const ext = filename.split('.').pop().toLowerCase();
    return ext || '?';
}

// --- + menu logic ---
addBtn.addEventListener("click", (e) => {
    e.stopPropagation();
    addMenu.classList.toggle("visible");
});

document.addEventListener("click", () => addMenu.classList.remove("visible"));
addMenu.addEventListener("click", (e) => e.stopPropagation());

attachFileMenuBtn.addEventListener("click", () => {
    fileInputHidden.click();
    addMenu.classList.remove("visible");
});

photoMenuBtn.addEventListener("click", () => {
    photoInputHidden.click();
    addMenu.classList.remove("visible");
});

// Crawl webpage — moved into + menu
crawlMenuBtn.addEventListener("click", () => {
    addMenu.classList.remove("visible");

    if (!selectedSubject || !selectedConversation) {
        alert("Please select a conversation first.");
        return;
    }

    appendBotMessage("Crawling page for document links...");

    chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
        chrome.runtime.sendMessage({
            action: "crawlPage",
            tabId: tabs[0].id
        }, (response) => {
            if (chrome.runtime.lastError) {
                appendBotMessage(`Error: ${chrome.runtime.lastError.message}`);
                return;
            }
            if (!response) {
                appendBotMessage("Error: No response from background script.");
                return;
            }
            if (response.error) {
                appendBotMessage(`Error: ${response.error}`);
                return;
            }
            handleCrawledLinks(response.links || [], selectedSubject.id);
        });
    });
});

// Stage files when picked
fileInputHidden.addEventListener("change", () => {
    const file = fileInputHidden.files[0];
    if (!file) return;
    pendingFiles.push(file);
    renderAttachedItems();
    fileInputHidden.value = '';
});

photoInputHidden.addEventListener("change", () => {
    const file = photoInputHidden.files[0];
    if (!file) return;
    pendingPhotos.push(file);
    renderAttachedItems();
    photoInputHidden.value = '';
});

function renderAttachedItems() {
    attachedFilesContainer.innerHTML = '';

    pendingFiles.forEach((file, i) => {
        const chip = document.createElement('div');
        chip.classList.add('attached-file-chip');
        chip.innerHTML = `
            <span class="chip-icon">${getFileExtension(file.name)}</span>
            <span class="chip-name">${file.name}</span>
            <button type="button" class="chip-remove" title="Remove">&times;</button>
        `;
        chip.querySelector('.chip-remove').addEventListener('click', () => {
            pendingFiles.splice(i, 1);
            renderAttachedItems();
        });
        attachedFilesContainer.appendChild(chip);
    });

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

// --- File upload helpers ---
async function uploadFile(file, subjectId, convId) {
    const formData = new FormData();
    formData.append("document", file);

    const response = await fetch(`http://localhost:3000/api/subjects/${subjectId}/conversations/${convId}/documents`, {
        method: "POST",
        credentials: 'include',
        body: formData,
    });

    if (!response.ok) {
        const errorData = await response.json().catch(() => ({ error: "Unknown upload error" }));
        throw new Error(`Server error: ${errorData.error}`);
    }
    return await response.json();
}

async function uploadPhoto(file, subjectId, convId) {
    const formData = new FormData();
    formData.append("photo", file);

    const response = await fetch(`http://localhost:3000/api/subjects/${subjectId}/conversations/${convId}/photos`, {
        method: "POST",
        credentials: 'include',
        body: formData,
    });

    if (!response.ok) {
        const errorData = await response.json().catch(() => ({ error: "Photo upload error" }));
        throw new Error(errorData.error);
    }
    return await response.json();
}

// Upload all pending items — returns photo IDs
async function uploadAllPending() {
    const hasFiles = pendingFiles.length > 0;
    const hasPhotos = pendingPhotos.length > 0;
    if (!hasFiles && !hasPhotos) return [];

    // Grey out chips
    attachedFilesContainer.querySelectorAll('.attached-file-chip').forEach(chip => {
        chip.classList.add('chip-uploading');
        const removeBtn = chip.querySelector('.chip-remove');
        if (removeBtn) removeBtn.remove();
        const spinner = document.createElement('span');
        spinner.classList.add('upload-spinner');
        chip.insertBefore(spinner, chip.firstChild);
    });

    const subjectId = selectedSubject.id;
    const convId = selectedConversation.id;
    const photoIds = [];

    const filesToUpload = [...pendingFiles];
    pendingFiles = [];
    for (const file of filesToUpload) {
        try {
            await uploadFile(file, subjectId, convId);
        } catch (err) {
            console.error("Upload failed:", err);
        }
    }

    const photosToUpload = [...pendingPhotos];
    pendingPhotos = [];
    for (const file of photosToUpload) {
        try {
            const result = await uploadPhoto(file, subjectId, convId);
            if (result.data && result.data.id) photoIds.push(result.data.id);
        } catch (err) {
            console.error("Photo upload failed:", err);
        }
    }

    attachedFilesContainer.innerHTML = '';
    return photoIds;
}

// --- Crawl helper ---

// MIME types we accept — everything else is rejected
const ALLOWED_MIME_TYPES = {
    'application/pdf':        'pdf',
    'application/msword':     'doc',
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document': 'docx',
    'application/vnd.ms-powerpoint': 'ppt',
    'application/vnd.openxmlformats-officedocument.presentationml.presentation': 'pptx',
    'text/plain':             'txt',
    // Some servers return generic binary type for office docs
    'application/octet-stream': null, // allowed only if filename has valid extension
};

const ALLOWED_EXTENSIONS_SET = new Set(['pdf', 'doc', 'docx', 'ppt', 'pptx', 'txt']);

/**
 * Extract a filename from the Content-Disposition header, if present.
 */
function getFilenameFromContentDisposition(header) {
    if (!header) return null;
    // Try filename*= (RFC 5987) first, then filename=
    const utf8Match = header.match(/filename\*\s*=\s*(?:UTF-8''|utf-8'')([^;\s]+)/i);
    if (utf8Match) return decodeURIComponent(utf8Match[1]);
    const match = header.match(/filename\s*=\s*"?([^";\n]+)"?/i);
    if (match) return match[1].trim();
    return null;
}

/**
 * Determine whether a file should be accepted based on its MIME type and filename.
 * Returns { accepted: boolean, ext: string|null }
 */
function validateDocument(contentType, filename) {
    const mime = (contentType || '').split(';')[0].trim().toLowerCase();
    const ext = filename ? filename.split('.').pop().toLowerCase() : null;

    // If MIME type is explicitly in our allow-list (and not octet-stream), accept it
    if (mime in ALLOWED_MIME_TYPES && mime !== 'application/octet-stream') {
        return { accepted: true, ext: ALLOWED_MIME_TYPES[mime] };
    }

    // For octet-stream or missing MIME, fall back to file extension check
    if (ext && ALLOWED_EXTENSIONS_SET.has(ext)) {
        return { accepted: true, ext };
    }

    // Reject everything else (HTML pages, images, scripts, ads, etc.)
    return { accepted: false, ext: null };
}

/**
 * Build a sensible filename for a downloaded document.
 * Priority: Content-Disposition > URL path filename > link title
 */
function resolveFilename(contentDispositionName, urlFilename, linkTitle, ext) {
    // 1. Content-Disposition name (most authoritative)
    if (contentDispositionName && contentDispositionName !== 'download') {
        return contentDispositionName;
    }
    // 2. URL-derived filename if it has a proper extension
    if (urlFilename && urlFilename !== 'download' && /\.\w+$/.test(urlFilename)) {
        return urlFilename;
    }
    // 3. Sanitised link title + extension
    const safeName = (linkTitle || 'document').replace(/[^a-zA-Z0-9_\- ]/g, '').trim().substring(0, 100) || 'document';
    return ext ? `${safeName}.${ext}` : safeName;
}

async function handleCrawledLinks(links, subjectId) {
    if (!links || links.length === 0) {
        appendBotMessage("No document links found on this page.");
        return;
    }

    const statusEl = appendBotMessage(`Found ${links.length} potential document links. Verifying and downloading...`);
    let successCount = 0;
    let errorCount = 0;
    let skippedCount = 0;

    for (const link of links) {
        try {
            statusEl.textContent = `Downloading: ${link.title || link.url}...`;
            const response = await fetch(link.url, { credentials: 'include' });
            if (!response.ok) throw new Error(`HTTP ${response.status}`);

            const contentType = response.headers.get('Content-Type') || '';
            const contentDisposition = response.headers.get('Content-Disposition');
            const cdFilename = getFilenameFromContentDisposition(contentDisposition);

            // Determine URL-based filename
            let urlFilename = link.filename || null;
            if (!urlFilename) {
                try { urlFilename = decodeURIComponent(new URL(link.url).pathname.split('/').pop()); } catch (_) {}
            }

            // Validate that this is actually a document we want
            const bestName = cdFilename || urlFilename || link.title;
            const validation = validateDocument(contentType, bestName);

            if (!validation.accepted) {
                skippedCount++;
                console.warn(`Skipped non-document: ${link.url} (type: ${contentType}, name: ${bestName})`);
                continue;
            }

            const blob = await response.blob();

            // Final filename
            const filename = resolveFilename(cdFilename, urlFilename, link.title, validation.ext);

            // Build a proper MIME type for the File object
            const knownMime = Object.entries(ALLOWED_MIME_TYPES).find(([, v]) => v === validation.ext);
            const fileMime = (knownMime && knownMime[0] !== 'application/octet-stream') ? knownMime[0] : blob.type;

            const file = new File([blob], filename, { type: fileMime });

            statusEl.textContent = `Uploading: ${file.name}...`;
            await uploadFile(file, subjectId, selectedConversation.id);
            successCount++;
        } catch (error) {
            errorCount++;
            console.error(`Failed to process ${link.url}:`, error);
        }
    }

    let msg = `Done. Uploaded ${successCount} document${successCount !== 1 ? 's' : ''}`;
    if (skippedCount) msg += `, skipped ${skippedCount} non-document file${skippedCount !== 1 ? 's' : ''}`;
    if (errorCount) msg += `, ${errorCount} failed`;
    statusEl.textContent = msg + '.';
}

// --- Query ---
queryBtn.addEventListener("click", sendQuery);
queryInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); sendQuery(); }
});

async function sendQuery() {
    const query = queryInput.value.trim();
    if (!query && !pendingFiles.length && !pendingPhotos.length) return;

    if (!selectedSubject || !selectedConversation) {
        alert("Please select a conversation first.");
        return;
    }

    queryInput.value = "";

    // Upload pending items first
    const photoIds = await uploadAllPending();

    // Show user bubble
    appendUserMessage(query);
    saveChatMessage(query, 'user');

    // Create streaming bot message
    const botEl = createStreamingBotMessage();
    botEl.textContent = "Thinking...";

    try {
        const queryBody = {
            query: query,
            enable_semantic_cache: document.getElementById('toggle-cache-ext').checked,
            enable_multi_hop: document.getElementById('toggle-multi-hop-ext').checked,
        };
        if (photoIds.length > 0) {
            queryBody.photo_ids = photoIds;
        }

        const response = await fetch(`http://localhost:3000/api/subjects/${selectedSubject.id}/query/optimized`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            credentials: 'include',
            body: JSON.stringify(queryBody),
        });

        if (!response.ok) {
            if (response.status === 401 || response.status === 403) {
                handleSessionExpired();
            } else {
                throw new Error(`HTTP error! status: ${response.status}`);
            }
            return;
        }

        botEl.textContent = "";
        let botResponse = '';
        const reader = response.body.getReader();
        const decoder = new TextDecoder();

        while (true) {
            const { done, value } = await reader.read();
            if (done) break;
            const raw = decoder.decode(value, { stream: true });
            const lines = raw.split('\n');
            for (const line of lines) {
                if (line.startsWith('data: ')) {
                    const data = line.slice(6);
                    if (data === '[DONE]') break;
                    if (data.startsWith('STATUS: ')) continue;
                    botResponse += data;
                    botEl.textContent = botResponse;
                    scrollToBottom();
                }
            }
        }

        if (botResponse.trim()) {
            saveChatMessage(botResponse, 'bot');
        }

    } catch (error) {
        botEl.textContent = "Error getting answer. Make sure the backend server is running.";
        console.error("Error:", error);
    }
}
