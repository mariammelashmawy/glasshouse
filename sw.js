// Glasshouse service worker: lets the app be installed on a phone. Data always comes live from the API.
self.addEventListener("install", e => self.skipWaiting());
self.addEventListener("activate", e => self.clients.claim());
self.addEventListener("fetch", () => {});
