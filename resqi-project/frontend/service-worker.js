self.addEventListener("install", () => {
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(self.clients.claim());
});

// Fired when the server sends a real push message (works even if the site is closed)
self.addEventListener("push", (event) => {
  let payload = { title: "ResQI Alert", body: "Check the app for details.", actions: [] };
  try {
    payload = event.data.json();
  } catch (e) {
    // fall back to defaults above
  }

  event.waitUntil(
    self.registration.showNotification(payload.title, {
      body: payload.body,
      tag: payload.tag || "resqi-alert",
      requireInteraction: true,
      actions: payload.actions && payload.actions.length > 0
        ? payload.actions
        : [
            { action: "safe", title: "I'm safe" },
            { action: "need_help", title: "I need help" }
          ]
    })
  );
});

// Fired when the user taps a notification or one of its action buttons
self.addEventListener("notificationclick", (event) => {
  const action = event.action; // "safe", "need_help", or "" (body click)
  event.notification.close();

  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((clientList) => {
      const status = action === "need_help" ? "need_help" : "safe";

      for (const client of clientList) {
        client.postMessage({ type: "SAFETY_RESPONSE", status });
      }

      if (clientList.length > 0) {
        return clientList[0].focus();
      }
      return self.clients.openWindow("/index.html");
    })
  );
});