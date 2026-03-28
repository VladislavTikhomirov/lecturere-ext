document.addEventListener('DOMContentLoaded', () => {
    const subjectsList = document.getElementById('subjects-list');
    const newSubjectForm = document.getElementById('new-subject-form');
    const documentsSection = document.getElementById('documents');
    const documentsHeading = document.getElementById('documents-heading');
    const documentsList = document.getElementById('documents-list');
    const newDocumentForm = document.getElementById('new-document-form');
    const chatSection = document.getElementById('chat-section');
    const chatWindow = document.getElementById('chat-window');
    const chatForm = document.getElementById('chat-form');
    const chatInput = document.getElementById('chat-input');
    const uploadDocButton = document.getElementById('upload-doc-button');
    const toggleCache = document.getElementById('toggle-cache');
    const toggleMultiHop = document.getElementById('toggle-multi-hop');

    let selectedSubjectId = null;

    function setActiveSubject(subjectElement) {
        // Remove active class from all subjects
        document.querySelectorAll('.subject-item').forEach(el => {
            el.classList.remove('active');
        });
        // Add active class to the clicked subject
        if (subjectElement) {
            subjectElement.classList.add('active');
        }
    }

    // Fetch and display subjects
    async function loadSubjects() {
        const response = await fetch('/api/subjects', {
            credentials: 'include',
        });

        if (response.ok) {
            const {
                data
            } = await response.json();
            subjectsList.innerHTML = '';
            data.forEach(subject => {
                const subjectElement = document.createElement('div');
                subjectElement.classList.add('subject-item');
                subjectElement.textContent = subject.name;
                subjectElement.dataset.subjectId = subject.id;
                subjectElement.addEventListener('click', () => {
                    setActiveSubject(subjectElement);
                    selectedSubjectId = subject.id;
                    // For now, we are hiding the documents and chat section
                    // when a new subject is selected.
                    documentsSection.style.display = 'none';
                    chatSection.style.display = 'block'; // Or 'flex' if needed
                    loadChatHistory(subject.id);
                });
                subjectsList.appendChild(subjectElement);
            });
        } else {
            alert('Failed to load subjects.');
        }
    }

    // Load documents for a subject
    async function loadDocuments(subjectId, subjectName) {
        const response = await fetch(`/api/subjects/${subjectId}/documents`, {
            credentials: 'include',
        });

        if (response.ok) {
            const {
                data
            } = await response.json();
            documentsList.innerHTML = '';
            data.forEach(doc => {
                const docElement = document.createElement('div');
                docElement.textContent = doc.file_name;
                documentsList.appendChild(docElement);
            });
            documentsHeading.textContent = `Documents for ${subjectName}`;
            documentsSection.style.display = 'block';
        } else {
            alert('Failed to load documents.');
        }
    }

    // Load chat history for a subject
    async function loadChatHistory(subjectId) {
        const response = await fetch(`/api/subjects/${subjectId}/chathistory`, {
            credentials: 'include',
        });

        if (response.ok) {
            const {
                data
            } = await response.json();
            chatWindow.innerHTML = '';
            data.forEach(message => {
                const messageElement = document.createElement('div');
                messageElement.classList.add('chat-message', `${message.sender}-message`);
                messageElement.textContent = message.message;
                chatWindow.appendChild(messageElement);
            });
        } else {
            alert('Failed to load chat history.');
        }
    }

    // Create a new subject
    newSubjectForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        const formData = new FormData(newSubjectForm);
        const data = Object.fromEntries(formData.entries());

        const response = await fetch('/api/subjects', {
            method: 'POST',
            credentials: 'include',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data)
        });

        if (response.ok) {
            newSubjectForm.reset();
            loadSubjects();
        } else {
            const error = await response.json();
            alert(error.error);
        }
    });
    
    // Toggle document upload section
    uploadDocButton.addEventListener('click', () => {
        if (selectedSubjectId) {
            const subjectName = document.querySelector(`.subject-item[data-subject-id='${selectedSubjectId}']`).textContent;
            loadDocuments(selectedSubjectId, subjectName);
            documentsSection.style.display = documentsSection.style.display === 'none' ? 'block' : 'none';
        } else {
            alert("Please select a subject first.");
        }
    });

    // Upload a new document
    newDocumentForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        const formData = new FormData();
        const fileField = document.querySelector('input[type="file"]');
        formData.append('file', fileField.files[0]);

        const response = await fetch(`/api/subjects/${selectedSubjectId}/documents`, {
            method: 'POST',
            credentials: 'include',
            body: formData
        });

        if (response.ok) {
            newDocumentForm.reset();
            const subjectName = document.querySelector(`.subject-item[data-subject-id='${selectedSubjectId}']`).textContent;
            loadDocuments(selectedSubjectId, subjectName);
        } else {
            const error = await response.json();
            alert(error.error);
        }
    });

    // Save chat message
    async function saveChatMessage(subjectId, message, sender) {
        await fetch(`/api/subjects/${subjectId}/chathistory`, {
            method: 'POST',
            credentials: 'include',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ message, sender })
        });
    }

    // Submit feedback for a bot response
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
                    method: 'POST',
                    credentials: 'include',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        query_text: queryText,
                        response_text: responseText,
                        rating: rating,
                    })
                });
                feedbackRow.innerHTML = '<span class="feedback-thanks">Thanks for your feedback!</span>';
            });
        });
        botMessageEl.appendChild(feedbackRow);
    }

    // Handle chat form submission
    chatForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        if (!selectedSubjectId) {
            alert("Please select a subject to start chatting.");
            return;
        }

        const message = chatInput.value;
        chatInput.value = '';

        const userMessage = document.createElement('div');
        userMessage.classList.add('chat-message', 'user-message');
        userMessage.textContent = message;
        chatWindow.appendChild(userMessage);

        saveChatMessage(selectedSubjectId, message, 'user');

        const response = await fetch(`/api/subjects/${selectedSubjectId}/query/optimized`, {
            method: 'POST',
            credentials: 'include',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                query: message,
                enable_semantic_cache: toggleCache.checked,
                enable_multi_hop: toggleMultiHop.checked,
            })
        });

        if (response.ok) {
            const reader = response.body.getReader();
            const decoder = new TextDecoder();
            let botMessage = document.createElement('div');
            botMessage.classList.add('chat-message', 'bot-message');
            chatWindow.appendChild(botMessage);
            let botResponse = '';

            function finishBotMessage() {
                saveChatMessage(selectedSubjectId, botResponse, 'bot');
                addFeedbackButtons(botMessage, selectedSubjectId, message, botResponse);
            }

            reader.read().then(function processText({ done, value }) {
                if (done) { finishBotMessage(); return; }
                const raw = decoder.decode(value, { stream: true });
                const lines = raw.split('\n');
                for (const line of lines) {
                    if (line.startsWith('data: ')) {
                        const data = line.slice(6);
                        if (data === '[DONE]') { finishBotMessage(); return; }
                        botResponse += data;
                        botMessage.textContent += data;
                    }
                }
                return reader.read().then(processText);
            });
        } else {
            const error = await response.json();
            alert(error.error);
        }
    });


    // Initial load
    loadSubjects();
});
