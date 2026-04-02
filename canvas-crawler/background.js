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
 * Only collects links that explicitly point to allowed document types.
 * Rejects ad links, tracker URLs, interactive download buttons without
 * a clear document URL, and any non-document resources.
 */
function collectDocumentLinks() {
  const ALLOWED_EXTENSIONS = /\.(pdf|pptx?|docx?|txt)(?:\?|#|$)/i;
  const CANVAS_FILE_DOWNLOAD = /\/files\/\d+\/download/i;

  // Domains / URL patterns commonly used by ads, trackers, etc.
  const BLOCKED_DOMAINS = /doubleclick|googlesyndication|googleadservices|facebook\.com\/tr|analytics|adservice|clickserv|tracker|popup/i;
  const BLOCKED_PATHS = /\/ad[sv]?\/|\/banner|\/click|\/track|\/pixel|\/beacon/i;

  const anchors = document.querySelectorAll("a[href]");
  const seen = new Set();
  const links = [];

  for (const a of anchors) {
    const href = a.href;
    if (!href || href.startsWith("javascript:") || href.startsWith("mailto:") || href.startsWith("data:")) continue;

    // Skip invisible / zero-size elements (ad iframes, hidden trackers)
    const rect = a.getBoundingClientRect();
    if (rect.width === 0 && rect.height === 0) continue;

    // Block known ad / tracker domains and paths
    if (BLOCKED_DOMAINS.test(href) || BLOCKED_PATHS.test(href)) continue;

    // Normalize: strip hash fragment for dedup
    const cleanUrl = href.split("#")[0];
    if (seen.has(cleanUrl)) continue;

    const title = (a.textContent.trim() || a.getAttribute("title") || "").substring(0, 200);

    // --- Match 1: URL contains an allowed file extension ---
    if (ALLOWED_EXTENSIONS.test(href)) {
      seen.add(cleanUrl);
      // Extract the filename from the URL path for a better default name
      const urlFilename = decodeURIComponent(
        new URL(href).pathname.split("/").pop() || ""
      ).replace(/\?.*$/, "");
      links.push({ title: title || urlFilename || "Untitled", url: cleanUrl, filename: urlFilename || null });
      continue;
    }

    // --- Match 2: Canvas /files/<id>/download pattern ---
    // Only trust these if they come from the same origin (the LMS itself)
    if (CANVAS_FILE_DOWNLOAD.test(href)) {
      try {
        const linkOrigin = new URL(href).origin;
        if (linkOrigin === window.location.origin) {
          seen.add(cleanUrl);
          // We don't know the real filename yet — the server will tell us
          // via Content-Disposition. Pass the link title as a hint.
          links.push({ title: title || "Canvas File", url: cleanUrl, filename: null });
        }
      } catch (_) { /* invalid URL, skip */ }
    }
  }

  return links;
}
