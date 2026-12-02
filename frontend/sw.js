/* FLORACARE Service Worker for optional Web Push & browser notification click handling */

self.addEventListener("push", (event) => {
  if (!event.data) return;
  let payload = {};
  try {
    payload = event.data.json();
  } catch {
    payload = { title: "FLORACARE Care Reminder", body: event.data.text() };
  }

  const title = payload.title || "FLORACARE Care Reminder";
  const options = {
    body: payload.body || "You have a scheduled plant care activity.",
    icon: "./assets/icons/floracare-mark.svg",
    data: { url: payload.url || "./pages/care-calendar.html" },
  };
  event.waitUntil(self.registration.showNotification(title, options));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const targetUrl = event.notification.data?.url || "./pages/care-calendar.html";
  event.waitUntil(clients.openWindow(targetUrl));
});
