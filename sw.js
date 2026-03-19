/* ═══════════════════════════════════════════════════════════════
   CamerJob Watch — Service Worker
   Gère le cache offline et les mises à jour en arrière-plan
   ═══════════════════════════════════════════════════════════════ */

const CACHE_NAME = 'camerajob-v2';
const CACHE_STATIC = 'camerajob-static-v2';
const CACHE_API    = 'camerajob-api-v2';

// Ressources à mettre en cache immédiatement à l'installation
const STATIC_ASSETS = [
  '/',
  '/offers',
  '/portails',
  '/sources',
  '/reports',
  '/cv',
  '/parametres',
  '/static/manifest.json',
];

// ── Installation ────────────────────────────────────────────────
self.addEventListener('install', event => {
  event.waitUntil(
    caches.open(CACHE_STATIC).then(cache => {
      return cache.addAll(STATIC_ASSETS).catch(() => {
        // Continuer même si certaines ressources échouent (mode offline)
      });
    }).then(() => self.skipWaiting())
  );
});

// ── Activation — nettoyer les vieux caches ──────────────────────
self.addEventListener('activate', event => {
  event.waitUntil(
    caches.keys().then(keys =>
      Promise.all(
        keys
          .filter(k => k !== CACHE_STATIC && k !== CACHE_API)
          .map(k => caches.delete(k))
      )
    ).then(() => self.clients.claim())
  );
});

// ── Interception des requêtes ───────────────────────────────────
self.addEventListener('fetch', event => {
  const url = new URL(event.request.url);

  // Ne pas intercepter les requêtes externes (Google Fonts, etc.)
  if (url.origin !== self.location.origin) return;

  // Requêtes API → Network First (données fraîches), fallback cache
  if (url.pathname.startsWith('/api/')) {
    event.respondWith(networkFirstApi(event.request));
    return;
  }

  // Pages HTML → Network First, fallback cache, fallback offline
  if (event.request.mode === 'navigate') {
    event.respondWith(networkFirstPage(event.request));
    return;
  }

  // Autres ressources statiques → Cache First
  event.respondWith(cacheFirst(event.request));
});

// ── Stratégie : Network First pour les pages ────────────────────
async function networkFirstPage(request) {
  try {
    const response = await fetch(request, { timeout: 8000 });
    const cache = await caches.open(CACHE_STATIC);
    cache.put(request, response.clone());
    return response;
  } catch {
    const cached = await caches.match(request);
    if (cached) return cached;
    // Page offline de secours
    return new Response(offlinePage(), {
      headers: { 'Content-Type': 'text/html; charset=utf-8' }
    });
  }
}

// ── Stratégie : Network First pour les API ──────────────────────
async function networkFirstApi(request) {
  try {
    const response = await fetch(request);
    if (response.ok) {
      const cache = await caches.open(CACHE_API);
      cache.put(request, response.clone());
    }
    return response;
  } catch {
    const cached = await caches.match(request);
    if (cached) return cached;
    return new Response(JSON.stringify({ error: 'Hors ligne', offline: true }), {
      headers: { 'Content-Type': 'application/json' }
    });
  }
}

// ── Stratégie : Cache First pour statiques ──────────────────────
async function cacheFirst(request) {
  const cached = await caches.match(request);
  if (cached) return cached;
  try {
    const response = await fetch(request);
    const cache = await caches.open(CACHE_STATIC);
    cache.put(request, response.clone());
    return response;
  } catch {
    return new Response('', { status: 404 });
  }
}

// ── Page offline de secours ─────────────────────────────────────
function offlinePage() {
  return `<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>CamerJob Watch — Hors ligne</title>
  <style>
    *{margin:0;padding:0;box-sizing:border-box}
    body{font-family:system-ui,sans-serif;background:#0F1117;color:#E6EDF3;
         display:flex;align-items:center;justify-content:center;min-height:100vh;text-align:center;padding:20px}
    .wrap{max-width:360px}
    .ico{font-size:64px;margin-bottom:20px}
    h1{font-size:22px;font-weight:800;margin-bottom:10px}
    p{font-size:14px;color:#8B949E;line-height:1.6;margin-bottom:24px}
    .flag{display:flex;gap:4px;justify-content:center;margin-bottom:20px}
    .flag span{width:40px;height:5px;border-radius:3px}
    button{background:#00A550;color:#fff;border:none;padding:12px 28px;
           border-radius:10px;font-size:15px;font-weight:700;cursor:pointer}
    button:hover{background:#007A3D}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="ico">📡</div>
    <div class="flag">
      <span style="background:#007A3D"></span>
      <span style="background:#CE1126"></span>
      <span style="background:#FCD116"></span>
    </div>
    <h1>CamerJob Watch</h1>
    <p>Vous êtes hors ligne.<br>
       Vérifiez votre connexion internet ou votre réseau local (LAN) et réessayez.</p>
    <button onclick="location.reload()">🔄 Réessayer</button>
  </div>
</body>
</html>`;
}

// ── Notifications push (futur) ──────────────────────────────────
self.addEventListener('push', event => {
  if (!event.data) return;
  const data = event.data.json();
  event.waitUntil(
    self.registration.showNotification(data.title || 'CamerJob Watch', {
      body: data.body || 'Nouvelles offres disponibles !',
      icon: '/static/icons/icon-192.png',
      badge: '/static/icons/icon-96.png',
      tag: 'camerajob-notif',
      data: { url: data.url || '/' }
    })
  );
});

self.addEventListener('notificationclick', event => {
  event.notification.close();
  event.waitUntil(
    clients.openWindow(event.notification.data.url || '/')
  );
});
