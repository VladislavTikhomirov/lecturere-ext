let currentLinks = [];

document.getElementById("crawlBtn").addEventListener("click", () => {
  chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
    chrome.runtime.sendMessage(
      { action: "crawlPage", tabId: tabs[0].id },
      (response) => {
        const list = document.getElementById("linksList");
        const downloadBtn = document.getElementById("downloadBtn");
        list.innerHTML = "";

        if (response && response.links && response.links.length > 0) {
          currentLinks = response.links;
          downloadBtn.disabled = false;

          response.links.forEach(({ title, url }) => {
            const li = document.createElement("li");
            const span = document.createElement("span");
            span.className = "title";
            span.textContent = title;

            const a = document.createElement("a");
            a.href = url;
            a.textContent = url;
            a.target = "_blank";
            a.className = "url";

            li.appendChild(span);
            li.appendChild(a);
            list.appendChild(li);
          });
        } else {
          list.innerHTML = "<li>No lecture files found.</li>";
          currentLinks = [];
          downloadBtn.disabled = true;
        }
      }
    );
  });
});

document.getElementById("downloadBtn").addEventListener("click", () => {
  if (currentLinks.length === 0) return;

  const blob = new Blob(
    [JSON.stringify({ files: currentLinks }, null, 2)],
    { type: "application/json" }
  );
  const url = URL.createObjectURL(blob);
  const filename = "canvas_links.json";

  chrome.downloads.download({
    url: url,
    filename: filename,
    saveAs: true
  });
});
