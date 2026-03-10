document.addEventListener('DOMContentLoaded', () => {
    const subjectsList = document.getElementById('subjects-list');
    const newSubjectForm = document.getElementById('new-subject-form');
    const documentsSection = document.getElementById('documents');
    const documentsHeading = document.getElementById('documents-heading');
    const documentsList = document.getElementById('documents-list');
    const newDocumentForm = document.getElementById('new-document-form');
    const chatSection = document.getElementById('chat-section');
    const chatHeading = document.getElementById('chat-heading');
    const chatWindow = document.getElementById('chat-window');
    const chatForm = document.getElementById('chat-form');
    const chatInput = document.getElementById('chat-input');
    let selectedSubjectId = null;

    // Fetch and display subjects
    async function loadSubjects() {
        const response = await fetch('/subjects', {
            headers: {
                'Authorization': `Bearer ${localStorage.getItem('token')}`
            }
        });

        if (response.ok) {
            const { data } = await response.json();
            subjectsList.innerHTML = '';
            data.forEach(subject => {
                const subjectElement = document.createElement('div');
                subjectElement.classList.add('subject-item');
                subjectElement.textContent = subject.name;
                subjectElement.dataset.subjectId = subject.id;
                subjectElement.addEventListener('click', () => {
                    loadDocuments(subject.id, subject.name);
                    selectedSubjectId = subject.id;
                    chatHeading.textContent = `Chat with ${subject.name}`;
                    chatSection.style.display = 'block';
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
        const response = await fetch(`/subjects/${subjectId}/documents`, {
            headers: {
                'Authorization': `Bearer ${localStorage.getItem('token')}`
            }
        });

        if (response.ok) {
            const { data } = await response.json();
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
        const response = await fetch(`/subjects/${subjectId}/chathistory`, {
            headers: {
                'Authorization': `Bearer ${localStorage.getItem('token')}`
            }
        });

        if (response.ok) {
            const { data } = await response.json();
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

        const response = await fetch('/subjects', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${localStorage.getItem('token')}`
            },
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

    // Upload a new document
    newDocumentForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        const formData = new FormData(newDocumentForm);
        
        const response = await fetch(`/subjects/${selectedSubjectId}/documents`, {
            method: 'POST',
            headers: {
                'Authorization': `Bearer ${localStorage.getItem('token')}`
            },
            body: formData
        });

        if (response.ok) {
            newDocumentForm.reset();
            loadDocuments(selectedSubjectId, documentsHeading.textContent.replace('Documents for ', ''));
        } else {
            const error = await response.json();
            alert(error.error);
        }
    });

    // Save chat message
    async function saveChatMessage(subjectId, message, sender) {
        await fetch(`/subjects/${subjectId}/chathistory`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${localStorage.getItem('token')}`
            },
            body: JSON.stringify({ message, sender })
        });
    }

    // Handle chat form submission
    chatForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        const message = chatInput.value;
        chatInput.value = '';

        const userMessage = document.createElement('div');
        userMessage.classList.add('chat-message', 'user-message');
        userMessage.textContent = message;
        chatWindow.appendChild(userMessage);

        saveChatMessage(selectedSubjectId, message, 'user');

        const response = await fetch(`/subjects/${selectedSubjectId}/query/optimized`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${localStorage.getItem('token')}`
            },
            body: JSON.stringify({ query: message })
        });

        if (response.ok) {
            const reader = response.body.getReader();
            const decoder = new TextDecoder();
            let botMessage = document.createElement('div');
            botMessage.classList.add('chat-message', 'bot-message');
            chatWindow.appendChild(botMessage);
            let botResponse = '';

            reader.read().then(function processText({ done, value }) {
                if (done) {
                    saveChatMessage(selectedSubjectId, botResponse, 'bot');
                    return;
                }
                const chunk = decoder.decode(value, { stream: true });
                botResponse += chunk;
                botMessage.textContent += chunk;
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
