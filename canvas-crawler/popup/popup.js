// --- Helper function for uploading a single file ---
async function uploadFile(file) {
  const formData = new FormData();
  formData.append("file", file);

  try {
    const response = await fetch("http://127.0.0.1:8000/uploadfile/", {
      method: "POST",
      body: formData,
    });
    if (!response.ok) {
        const errorData = await response.json().catch(() => ({ detail: "Unknown error" }));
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
async function handleCrawledLinks(links) {
  if (!links || links.length === 0) {
    alert("No document links found on this page.");
    return;
  }

  const statusDiv = document.getElementById("answerDiv");
  statusDiv.innerText = `Found ${links.length} files. Starting download and upload...`;

  let successCount = 0;
  let errorCount = 0;

  for (const link of links) {
    try {
      statusDiv.innerText = `Downloading: ${link.title}...`;
      
      // Fetch the file from the web.
      const response = await fetch(link.url);
      if (!response.ok) {
        throw new Error(`HTTP error! status: ${response.status}`);
      }
      const blob = await response.blob();
      
      const filename = new URL(link.url).pathname.split('/').pop();
      const file = new File([blob], filename || "downloaded_file", { type: blob.type });

      statusDiv.innerText = `Uploading: ${file.name}...`;
      await uploadFile(file);
      
      successCount++;
    } catch (error) {
      errorCount++;
      console.error(`Failed to process ${link.url}:`, error);
      statusDiv.innerText = `Error processing ${link.title}: ${error.message}`;
    }
  }

  alert(`Crawling and uploading complete!\nSuccessfully uploaded: ${successCount}\nFailed: ${errorCount}`);
  statusDiv.innerText = `Finished. Uploaded ${successCount} files.`;
}


// --- Event Listeners ---

document.getElementById("crawlBtn").addEventListener("click", () => {
  const statusDiv = document.getElementById("answerDiv");
  statusDiv.innerText = "Crawling page for document links...";
  
  chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
    chrome.runtime.sendMessage(
      { action: "crawlPage", tabId: tabs[0].id },
      (response) => {
        if (chrome.runtime.lastError) {
          alert(`Error: ${chrome.runtime.lastError.message}`);
          statusDiv.innerText = `Error: ${chrome.runtime.lastError.message}`;
          return;
        }
        if (response.error) {
          alert(`Error: ${response.error}`);
          statusDiv.innerText = `Error: ${response.error}`;
          return;
        }
        console.log("Found links:", response.links);
        handleCrawledLinks(response.links);
      }
    );
  });
});

const fileInput = document.getElementById("fileInput");

document.getElementById("uploadBtn").addEventListener("click", () => {
  fileInput.click();
});

fileInput.addEventListener("change", async (event) => {
  const file = event.target.files[0];
  if (!file) return;

  const statusDiv = document.getElementById("answerDiv");
  statusDiv.innerText = `Uploading ${file.name}...`;

  try {
    const data = await uploadFile(file);
    alert(`File uploaded successfully! Chunks created: ${data.chunk_count}`);
    statusDiv.innerText = `Successfully uploaded ${file.name}.`;
  } catch (error) {
    alert(error.message);
    statusDiv.innerText = `Error: ${error.message}`;
  }
});

const queryInput = document.getElementById("queryInput");
const queryBtn = document.getElementById("queryBtn");
const answerDiv = document.getElementById("answerDiv");

queryBtn.addEventListener("click", async () => {
  const query = queryInput.value;
  if (!query) return;

  answerDiv.innerText = "Thinking...";

  try {
    const response = await fetch("http://127.0.0.1:8000/query/optimized", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query: query }),
    });

    if (!response.ok) {
        throw new Error(`HTTP error! status: ${response.status}`);
    }

    answerDiv.innerText = "";
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    
    while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        const chunk = decoder.decode(value, { stream: true });
        answerDiv.innerText += chunk;
    }

  } catch (error) {
    answerDiv.innerText = "Error getting answer. Make sure the backend server is running.";
    console.error("Error:", error);
  }
});
