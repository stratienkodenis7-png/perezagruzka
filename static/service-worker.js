importScripts('/firebase-messaging-sw.js');
const CACHE_NAME = 'perezagruzka-v10'; // Меняйте версию при каждом обновлении!

self.addEventListener('install', (event) => {
  // Активируем новый Service Worker сразу, не дожидаясь закрытия вкладок
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  // Удаляем ВСЕ старые кэши, кроме текущего
  event.waitUntil(
    caches.keys().then((keys) => {
      return Promise.all(
        keys.filter((key) => key !== CACHE_NAME)
            .map((key) => caches.delete(key))
      );
    }).then(() => self.clients.claim()) // Захватываем контроль над страницей сразу
  );
});

self.addEventListener('fetch', (event) => {
  // Стратегия "Network First" для HTML и "Stale-While-Revalidate" для остального
  // Но проще всего — всегда идти в сеть за свежими данными
  event.respondWith(
    fetch(event.request).catch(() => caches.match(event.request))
  );
});
