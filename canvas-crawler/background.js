chrome.runtime.onMessage.addListener((request, sender, sendResponse) => {
  if (request.action === "crawlPage") {
    // The popup sends tabId explicitly — sender.tab is undefined for popup messages
    const tabId = request.tabId;
    if (!tabId) {
      sendResponse({ error: "No tab ID provided." });
      return;
    }

    chrome.scripting.executeScript(
      {
        target: { tabId: tabId },
        func: collectDocumentLinks
      },
      (results) => {
        if (chrome.runtime.lastError) {
          console.error("Crawl error:", chrome.runtime.lastError.message);
          sendResponse({ error: chrome.runtime.lastError.message });
          return;
        }
        if (!results || !results[0]) {
          sendResponse({ error: "No results from page script." });
          return;
        }
        sendResponse({ links: results[0].result });
      }
    );
    return true; // keep channel open for async response
  }
});

/**
 * Injected into the active tab. Scans all anchor elements and collects
 * links to document files (PDF, PPTX, PPT, DOCX, DOC, TXT).
 *
 * Handles common LMS patterns:
 *   - Direct file URLs: /lecture.pdf
 *   - URLs with query params: /file.pdf?download=1
 *   - Canvas download links: /files/12345/download
 *   - Embedded viewer links with file param: ?file=lecture.pdf
 */
function collectDocumentLinks() {
  const FILE_PATTERN = /\.(pdf|pptx?|docx?|txt)(?:\?|#|$)/i;
  const CANVAS_DOWNLOAD = /\/files\/\d+\/download/i;

  const anchors = document.querySelectorAll("a[href]");
  const seen = new Set();
  const links = [];

  for (const a of anchors) {
    const href = a.href;
    if (!href || href.startsWith("javascript:") || href.startsWith("mailto:")) continue;

    // Normalize: strip hash fragment for dedup
    const cleanUrl = href.split("#")[0];
    if (seen.has(cleanUrl)) continue;

    const title = a.textContent.trim() || a.getAttribute("title") || "Untitled Link";

    if (FILE_PATTERN.test(href) || CANVAS_DOWNLOAD.test(href)) {
      seen.add(cleanUrl);
      links.push({ title, url: cleanUrl });
    }
  }

  return links;
}
