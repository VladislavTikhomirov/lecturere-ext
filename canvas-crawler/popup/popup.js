// --- UI Elements ---
const loginView = document.getElementById("login-view");
const subjectView = document.getElementById("subject-view");
const mainView = document.getElementById("main-view");

const loginBtn = document.getElementById("loginBtn");
const newAccountLink = document.getElementById("newAccountLink");
const forgotPasswordLink = document.getElementById("forgotPasswordLink");

const popupSubjectsList = document.getElementById("popup-subjects-list");
const backToSubjectsBtn = document.getElementById("back-to-subjects");
const activeSubjectName = document.getElementById("active-subject-name");

const crawlBtn = document.getElementById("crawlBtn");
const uploadBtn = document.getElementById("uploadBtn");
const fileInput = document.getElementById("fileInput");
const queryInput = document.getElementById("queryInput");
const queryBtn = document.getElementById("queryBtn");
const answerDiv = document.getElementById("answerDiv");

// --- View switching ---
function showLoginView() {
    loginView.style.display = "block";
    subjectView.style.display = "none";
    mainView.style.display = "none";
}

function showSubjectView() {
    loginView.style.display = "none";
    subjectView.style.display = "block";
    mainView.style.display = "none";
    loadSubjects();
}

function showMainView(subject) {
    loginView.style.display = "none";
    subjectView.style.display = "none";
    mainView.style.display = "block";
    activeSubjectName.textContent = subject.name;
}

// --- Session Handling ---
function handleInvalidToken() {
    chrome.storage.local.remove(['token', 'selectedSubject'], () => {
        alert("Your session has expired. Please log in again.");
        showLoginView();
    });
}

// --- Initial Check ---
function initialize() {
    chrome.storage.local.get(['token', 'selectedSubject'], function(result) {
        if (result.token) {
            if (result.selectedSubject) {
                showMainView(result.selectedSubject);
            } else {
                showSubjectView();
            }
        } else {
            // If no token in storage, try to get it from the active tab (the website)
            chrome.tabs.query({ active: true, currentWindow: true }, function(tabs) {
                if (tabs[0] && tabs[0].url.startsWith('http://localhost:3000')) {
                    chrome.tabs.sendMessage(tabs[0].id, { action: 'getToken' }, function(response) {
                        if (chrome.runtime.lastError) {
                            // Could happen if the content script is not injected yet
                            console.log("Could not establish connection. Assuming not logged in.");
                            showLoginView();
                            return;
                        }

                        if (response && response.token) {
                            chrome.storage.local.set({ token: response.token }, () => {
                                showSubjectView();
                            });
                        } else {
                            showLoginView();
                        }
                    });
                } else {
                    showLoginView();
                }
            });
        }
    });
}

initialize();


// --- Authentication ---
loginBtn.addEventListener("click", async () => {
    const email = document.getElementById('email').value;
    const password = document.getElementById('password').value;

    try {
        const response = await fetch("http://localhost:3000/login", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                email,
                password
            }),
        });

        if (response.ok) {
            const data = await response.json();
            chrome.storage.local.set({ token: data.token }, () => {
                showSubjectView();
            });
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
    chrome.tabs.create({
        url: "http://localhost:3000/register"
    });
});

forgotPasswordLink.addEventListener("click", (e) => {
    e.preventDefault();
    chrome.tabs.create({
        url: "http://localhost:3000/forgot-password"
    });
});

// --- Subject Handling ---
async function loadSubjects() {
    chrome.storage.local.get('token', async function(result) {
        if (!result.token) {
            handleInvalidToken();
            return;
        }

        try {
            const response = await fetch("http://localhost:3000/api/subjects", {
                headers: {
                    'Authorization': `Bearer ${result.token}`
                }
            });

            if (response.ok) {
                const {
                    data
                } = await response.json();
                popupSubjectsList.innerHTML = '';
                data.forEach(subject => {
                    const subjectElement = document.createElement('div');
                    subjectElement.classList.add('popup-subject-item');
                    subjectElement.textContent = subject.name;
                    subjectElement.addEventListener('click', () => {
                        chrome.storage.local.set({
                            selectedSubject: subject
                        }, () => {
                            showMainView(subject);
                        });
                    });
                    popupSubjectsList.appendChild(subjectElement);
                });
            } else if (response.status === 401 || response.status === 403) {
                handleInvalidToken();
            } else {
                alert('Failed to load subjects.');
            }
        } catch (error) {
            alert("Error loading subjects. Is the server running?");
            console.error("Error:", error);
        }
    });
}

backToSubjectsBtn.addEventListener("click", () => {
    chrome.storage.local.remove('selectedSubject', showSubjectView);
});


// --- Helper function for uploading a single file ---
async function uploadFile(file, subjectId) {
    const formData = new FormData();
    formData.append("file", file);

    try {
        const response = await fetch(`http://127.0.0.1:8000/subjects/${subjectId}/uploadfile/`, {
            method: "POST",
            body: formData,
        });
        if (!response.ok) {
            const errorData = await response.json().catch(() => ({
                detail: "Unknown error"
            }));
            throw new Error(`Server error: ${errorData.detail}`);
        }
        const data = await response.json();
        console.log("Upload successful:", data);
        return data;
    } catch (error) {
        console.error("Upload error:", error);
        throw new Error(`Failed to upload ${file.name}. Make sure the backend is running.`);
    }
}

// --- Helper function to process crawled links ---
async function handleCrawledLinks(links, subjectId) {
    if (!links || links.length === 0) {
        alert("No document links found on this page.");
        return;
    }

    answerDiv.innerText = `Found ${links.length} files. Starting download and upload...`;

    let successCount = 0;
    let errorCount = 0;

    for (const link of links) {
        try {
            answerDiv.innerText = `Downloading: ${link.title}...`;

            // Fetch the file from the web.
            const response = await fetch(link.url);
            if (!response.ok) {
                throw new Error(`HTTP error! status: ${response.status}`);
            }
            const blob = await response.blob();

            const filename = new URL(link.url).pathname.split('/').pop();
            const file = new File([blob], filename || "downloaded_file", {
                type: blob.type
            });

            answerDiv.innerText = `Uploading: ${file.name}...`;
            await uploadFile(file, subjectId);

            successCount++;
        } catch (error) {
            errorCount++;
            console.error(`Failed to process ${link.url}:`, error);
            answerDiv.innerText = `Error processing ${link.title}: ${error.message}`;
        }
    }

    alert(`Crawling and uploading complete!
Successfully uploaded: ${successCount}
Failed: ${errorCount}`);
    answerDiv.innerText = `Finished. Uploaded ${successCount} files.`;
}


// --- Event Listeners for main view ---

crawlBtn.addEventListener("click", () => {
    chrome.storage.local.get('selectedSubject', function(result) {
        if (!result.selectedSubject) {
            alert("Please select a subject first.");
            return;
        }

        answerDiv.innerText = "Crawling page for document links...";

        chrome.tabs.query({
            active: true,
            currentWindow: true
        }, (tabs) => {
            chrome.runtime.sendMessage({
                action: "crawlPage",
                tabId: tabs[0].id
            }, (response) => {
                if (chrome.runtime.lastError) {
                    alert(`Error: ${chrome.runtime.lastError.message}`);
                    answerDiv.innerText = `Error: ${chrome.runtime.lastError.message}`;
                    return;
                }
                if (response.error) {
                    alert(`Error: ${response.error}`);
                    answerDiv.innerText = `Error: ${response.error}`;
                    return;
                }
                console.log("Found links:", response.links);
                handleCrawledLinks(response.links, result.selectedSubject.id);
            });
        });
    });
});

uploadBtn.addEventListener("click", () => {
    chrome.storage.local.get('selectedSubject', function(result) {
        if (!result.selectedSubject) {
            alert("Please select a subject first.");
            return;
        }
        fileInput.click();
    });
});

fileInput.addEventListener("change", async (event) => {
    const file = event.target.files[0];
    if (!file) return;

    chrome.storage.local.get('selectedSubject', async function(result) {
        if (!result.selectedSubject) {
            alert("Please select a subject first.");
            return;
        }

        answerDiv.innerText = `Uploading ${file.name}...`;

        try {
            const data = await uploadFile(file, result.selectedSubject.id);
            alert(`File uploaded successfully! Chunks created: ${data.chunk_count}`);
            answerDiv.innerText = `Successfully uploaded ${file.name}.`;
        } catch (error) {
            alert(error.message);
            answerDiv.innerText = `Error: ${error.message}`;
        }
    });
});

queryBtn.addEventListener("click", async () => {
    const query = queryInput.value;
    if (!query) return;

    chrome.storage.local.get('selectedSubject', async function(result) {
        if (!result.selectedSubject) {
            alert("Please select a subject first.");
            return;
        }

        answerDiv.innerText = "Thinking...";

        try {
            const response = await fetch(`http://127.0.0.1:8000/subjects/${result.selectedSubject.id}/query/optimized`, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json"
                },
                body: JSON.stringify({
                    query: query
                }),
            });

            if (!response.ok) {
                if (response.status === 401 || response.status === 403) {
                    handleInvalidToken();
                } else {
                    throw new Error(`HTTP error! status: ${response.status}`);
                }
                return;
            }

            answerDiv.innerText = "";
            const reader = response.body.getReader();
            const decoder = new TextDecoder();

            while (true) {
                const {
                    done,
                    value
                } = await reader.read();
                if (done) break;
                const chunk = decoder.decode(value, {
                    stream: true
                });
                answerDiv.innerText += chunk;
            }

        } catch (error) {
            answerDiv.innerText = "Error getting answer. Make sure the backend server is running.";
            console.error("Error:", error);
        }
    });
});
