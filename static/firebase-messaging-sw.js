importScripts('https://www.gstatic.com/firebasejs/10.12.2/firebase-app-compat.js');
importScripts('https://www.gstatic.com/firebasejs/10.12.2/firebase-messaging-compat.js');

firebase.initializeApp({
  apiKey: "AIzaSyDtm0Zb7IO7PGDhHusicWzK7K2gVqB4SjQ",
  authDomain: "perezagruzka-5567d.firebaseapp.com",
  projectId: "perezagruzka-5567d",
  storageBucket: "perezagruzka-5567d.firebasestorage.app",
  messagingSenderId: "489164122222",
  appId: "1:489164122222:web:02d77ac54953a4f1cb5e7f"
});

const messaging = firebase.messaging();

messaging.onBackgroundMessage(function(payload) {
  const notification = payload.notification || {};
  const data = payload.data || {};
  const title = notification.title || data.title || "Перезагрузка";
  const options = {
    body: notification.body || data.body || "",
    icon: "/static/icon-192.png",
    badge: "/static/icon-192.png",
    data: {
      url: data.url || "/"
    }
  };
  self.registration.showNotification(title, options);
});

self.addEventListener('notificationclick', function(event) {
  event.notification.close();
  const urlToOpen = (event.notification.data && event.notification.data.url) || "/";

  event.waitUntil(
    clients.matchAll({ type: 'window', includeUncontrolled: true }).then(function(clientList) {
      for (const client of clientList) {
        if (client.url.indexOf(self.location.origin) !== -1 && 'focus' in client) {
          client.focus();
          if ('navigate' in client) {
            return client.navigate(urlToOpen);
          }
          return;
        }
      }
      if (clients.openWindow) {
        return clients.openWindow(urlToOpen);
      }
    })
  );
});
