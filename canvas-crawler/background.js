chrome.runtime.onMessage.addListener((request, sender, sendResponse) => {
  if (request.action === "crawlPage") {
    chrome.scripting.executeScript(
      {
        target: { tabId: sender.tab.id },
        func: collectLectureLinksWithTitles
      },
      (results) => {
        if (chrome.runtime.lastError) {
          console.error(chrome.runtime.lastError);
          sendResponse({ error: "Failed to execute script." });
          return;
        }
        sendResponse({ links: results[0].result });
      }
    );
    return true; // keep channel open for async response
  }
});

function collectLectureLinksWithTitles() {
  const anchors = document.querySelectorAll("<a[href]");
  const seen = new Set();
  const links = [];

  for (const a of anchors) {
    const href = a.href;
    const title = a.textContent.trim() || a.getAttribute("title") || "Untitled Link";

    if (href.match(/\.(pdf|pptx?|docx?|txt|zip|csv|xlsx?)$/i) && !seen.has(href)) {
      links.push({ title, url: href });
      seen.add(href);
    }
  }

  return links;
}
