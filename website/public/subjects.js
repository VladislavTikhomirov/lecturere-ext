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
        const response = await fetch('http://127.0.0.1:8000/api/subjects', {
            headers: {
                'Authorization': `Bearer ${localStorage.getItem('token')}`
            }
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
        const response = await fetch(`http://127.0.0.1:8000/api/subjects/${subjectId}/documents`, {
            headers: {
                'Authorization': `Bearer ${localStorage.getItem('token')}`
            }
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
        const response = await fetch(`http://127.0.0.1:8000/api/subjects/${subjectId}/chathistory`, {
            headers: {
                'Authorization': `Bearer ${localStorage.getItem('token')}`
            }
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

        const response = await fetch('http://127.0.0.1:8000/api/subjects', {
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

        const response = await fetch(`http://127.0.0.1:8000/api/subjects/${selectedSubjectId}/documents`, {
            method: 'POST',
            headers: {
                'Authorization': `Bearer ${localStorage.getItem('token')}`
            },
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
        await fetch(`http://127.0.0.1:8000/api/subjects/${subjectId}/chathistory`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${localStorage.getItem('token')}`
            },
            body: JSON.stringify({
                message,
                sender
            })
        });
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

        const response = await fetch(`http://127.0.0.1:8000/subjects/${selectedSubjectId}/query/optimized`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${localStorage.getItem('token')}`
            },
            body: JSON.stringify({
                query: message
            })
        });

        if (response.ok) {
            const reader = response.body.getReader();
            const decoder = new TextDecoder();
            let botMessage = document.createElement('div');
            botMessage.classList.add('chat-message', 'bot-message');
            chatWindow.appendChild(botMessage);
            let botResponse = '';

            reader.read().then(function processText({
                done,
                value
            }) {
                if (done) {
                    saveChatMessage(selectedSubjectId, botResponse, 'bot');
                    return;
                }
                const chunk = decoder.decode(value, {
                    stream: true
                });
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
