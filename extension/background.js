const SERVER_URL = "http://127.0.0.1:5000";

// Clicking the toolbar icon just opens the panel.
chrome.action.onClicked.addListener((tab) => {
  if (tab.windowId !== undefined) {
    chrome.sidePanel.open({ windowId: tab.windowId });
  }
});

// The keyboard shortcut opens the panel AND sends the active tab's URL.
chrome.commands.onCommand.addListener(async (command) => {
  if (command !== "download-video") return;

  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab || !tab.url) return;

  if (tab.windowId !== undefined) {
    await chrome.sidePanel.open({ windowId: tab.windowId });
  }

  try {
    await fetch(`${SERVER_URL}/api/download`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url: tab.url }),
    });
    // The side panel gets the actual result over its own WebSocket
    // connection to the server, so nothing further is needed here.
  } catch (err) {
    // Side panel shows a friendly version of this if it's open;
    // this console line helps when debugging with the panel closed.
    console.error("Reel Grabber: could not reach local server.", err);
  }
});
