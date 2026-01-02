document.getElementById("crawlBtn").addEventListener("click", () => {
  chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
    chrome.runtime.sendMessage(
      { action: "crawlPage", tabId: tabs[0].id },
      (response) => {
        console.log("Crawling finished.", response);
        alert("Crawling finished. Check the console for details.");
      }
    );
  });
});

const fileInput = document.getElementById("fileInput");

document.getElementById("uploadBtn").addEventListener("click", () => {
  fileInput.click();
});

fileInput.addEventListener("change", (event) => {
  const file = event.target.files[0];
  if (!file) {
    return;
  }

  const formData = new FormData();
  formData.append("file", file);

  fetch("http://127.0.0.1:8000/uploadfile/", {
    method: "POST",
    body: formData,
  })
    .then((response) => response.json())
    .then((data) => {
      alert(`File uploaded successfully! Chunks created: ${data.chunk_count}`);
      console.log(data);
    })
    .catch((error) => {
      alert("Error uploading file. Make sure the backend server is running.");
      console.error("Error:", error);
    });
});

const queryInput = document.getElementById("queryInput");
const queryBtn = document.getElementById("queryBtn");
const answerDiv = document.getElementById("answerDiv");

queryBtn.addEventListener("click", () => {
  const query = queryInput.value;
  if (!query) {
    return;
  }

  answerDiv.innerText = "Thinking...";

  fetch("http://127.0.0.1:8000/query/", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ query: query }),
  })
    .then((response) => response.text())
    .then((data) => {
      answerDiv.innerText = data;
    })
    .catch((error) => {
      answerDiv.innerText = "Error getting answer. Make sure the backend server is running.";
      console.error("Error:", error);
    });
});
