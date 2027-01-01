importScripts('/firebase-messaging-sw.js');

const CACHE_NAME = 'perezagruzka-v12'; // Меняйте версию при каждом обновлении!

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
  const req = event.request;

  // 1. Пропускаем все не-GET запросы (POST/PUT/DELETE/HEAD) — идут напрямую в сеть.
  //    Это главный фикс: раньше SW ломал POST /register, /buy-now, /checkout, /cart/*, /push/*.
  if (req.method !== 'GET') {
    return;
  }

  // 2. Только свой origin (не лезем в Firebase / gstatic / внешние)
  let url;
  try {
    url = new URL(req.url);
  } catch (e) {
    return;
  }
  if (url.origin !== self.location.origin) {
    return;
  }

  // 3. Не перехватываем динамику и служебные файлы
  if (
    url.pathname.startsWith('/push/') ||
    url.pathname.startsWith('/qr/') ||
    url.pathname.startsWith('/admin/') ||
    url.pathname.startsWith('/staff/') ||
    url.pathname === '/service-worker.js' ||
    url.pathname === '/firebase-messaging-sw.js'
  ) {
    return;
  }

  // 4. Network First для всего остального GET.
  //    При ошибке сети — кэш; если в кэше нет — корректный Response (503), а не undefined.
  event.respondWith(
    fetch(req)
      .then((resp) => {
        // Кэшируем только успешные same-origin GET-ответы
        if (resp && resp.status === 200 && resp.type === 'basic') {
          const clone = resp.clone();
          caches.open(CACHE_NAME)
            .then((c) => c.put(req, clone))
            .catch(() => {});
        }
        return resp;
      })
      .catch(async () => {
        const cached = await caches.match(req);
        if (cached) {
          return cached;
        }
        return new Response('Offline', {
          status: 503,
          statusText: 'Service Unavailable',
          headers: { 'Content-Type': 'text/plain; charset=utf-8' }
        });
      })
  );
});
