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
function handleSessionExpired() {
    chrome.storage.local.remove('selectedSubject', () => {
        alert("Your session has expired. Please log in again.");
        showLoginView();
    });
}

// --- Initial Check ---
async function initialize() {
    try {
        const response = await fetch("http://localhost:3000/api/session", {
            credentials: 'include' // Important for sending cookies
        });

        if (response.ok) {
            // Session is valid
            chrome.storage.local.get('selectedSubject', function(result) {
                if (result.selectedSubject) {
                    showMainView(result.selectedSubject);
                } else {
                    showSubjectView();
                }
            });
        } else {
            // Session is not valid or expired
            showLoginView();
        }
    } catch (error) {
        // Server is likely not running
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
            headers: {
                "Content-Type": "application/json"
            },
            credentials: 'include', // Important for receiving cookies
            body: JSON.stringify({
                email,
                password
            }),
        });

        if (response.ok) {
            // No need to handle token, the browser stores the cookie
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
    try {
        const response = await fetch("http://localhost:3000/api/subjects", {
            credentials: 'include' // Send cookies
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
    chrome.storage.local.remove('selectedSubject', showSubjectView);
});


// --- Helper function for uploading a single file ---
async function uploadFile(file, subjectId) {
    const formData = new FormData();
    formData.append("document", file); // The server expects the field name to be 'document'

    try {
        // This endpoint is on the Node.js server which now acts as a proxy
        const response = await fetch(`http://localhost:3000/api/subjects/${subjectId}/documents`, {
            method: "POST",
            credentials: 'include', // Send auth cookie
            body: formData,
        });

        if (!response.ok) {
            const errorData = await response.json().catch(() => ({
                error: "Unknown upload error"
            }));
            throw new Error(`Server error: ${errorData.error}`);
        }
        const data = await response.json();
        console.log("Upload successful:", data);
        return data;
    } catch (error) {
        console.error("Upload error:", error);
        throw new Error(`Failed to upload ${file.name}. Make sure both servers are running.`);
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
            alert(`File uploaded successfully!`);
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
            // Corrected to use the Node.js proxy endpoint
            const response = await fetch(`http://localhost:3000/api/subjects/${result.selectedSubject.id}/query/optimized`, {
                method: "POST",
                headers: {
                    "Content-Type": "application/json"
                },
                credentials: 'include', // Send auth cookie
                body: JSON.stringify({
                    query: query,
                    enable_semantic_cache: document.getElementById('toggle-cache-ext').checked,
                    enable_multi_hop: document.getElementById('toggle-multi-hop-ext').checked,
                }),
            });

            if (!response.ok) {
                if (response.status === 401 || response.status === 403) {
                    handleSessionExpired();
                } else {
                    throw new Error(`HTTP error! status: ${response.status}`);
                }
                return;
            }

            answerDiv.innerText = "";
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
                        // Skip STATUS lines in the extension — just show the answer
                        if (data.startsWith('STATUS: ')) continue;
                        answerDiv.innerText += data;
                    }
                }
            }

        } catch (error) {
            answerDiv.innerText = "Error getting answer. Make sure the backend server is running.";
            console.error("Error:", error);
        }
    });
});
