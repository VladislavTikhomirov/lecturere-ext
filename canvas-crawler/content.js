// Listen for a message from the popup
chrome.runtime.onMessage.addListener((request, sender, sendResponse) => {
    if (request.action === 'getToken') {
        // Inject a script into the page to access localStorage
        const script = document.createElement('script');
        script.textContent = `
            (function() {
                const token = localStorage.getItem('token');
                window.postMessage({ type: 'FROM_PAGE', token: token }, '*');
            })();
        `;
        (document.head || document.documentElement).appendChild(script);
        script.remove();

        // Listen for the response from the injected script
        window.addEventListener('message', function handleTokenResponse(event) {
            if (event.source === window && event.data.type === 'FROM_PAGE') {
                sendResponse({ token: event.data.token });
                window.removeEventListener('message', handleTokenResponse);
            }
        });

        return true; // Indicates that the response is asynchronous
    }
});

console.log("Canvas Crawler content script loaded and ready to share session.");

