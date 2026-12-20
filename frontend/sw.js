/* Sewa Tracker service worker: offline shell, static cache, public API cache fallback. */
// Bump VERSION on every frontend release so installed PWAs drop their old cache.
const VERSION = "sewa-v2";
const STATIC_CACHE = `${VERSION}-static`;
const PUBLIC_API_CACHE = `${VERSION}-public-api`;
const PRECACHE = [
  "/", "/offline.html", "/index.html", "/manifest.json",
  "/css/tokens.css", "/css/base.css", "/css/components.css",
  "/js/app.js", "/js/api.js", "/js/auth.js", "/js/i18n.js", "/js/router.js", "/js/bs.js",
  "/js/components/ui.js", "/js/components/bs-datepicker.js", "/js/components/charts.js",
  "/js/components/forms.js", "/js/components/dropzone.js", "/js/components/form-builder.js",
  "/js/components/template-editor.js",
  "/js/pages/public.js", "/js/pages/auth.js", "/js/pages/citizen.js", "/js/pages/staff.js",
  "/js/pages/admin.js", "/js/pages/super.js",
  "/i18n/ne.json", "/i18n/en.json", "/i18n/awa.json",
  "/assets/fonts/noto-sans-devanagari-variable.woff2", "/assets/fonts/inter-latin-variable.woff2",
  "/assets/chart.umd.min.js", "/assets/icons/favicon.svg", "/assets/icons/icon-192.png", "/assets/icons/icon-512.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(STATIC_CACHE).then((cache) => Promise.allSettled(PRECACHE.map((url) => cache.add(url)))).then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) => Promise.all(keys.filter((key) => !key.startsWith(VERSION)).map((key) => caches.delete(key)))).then(() => self.clients.claim())
  );
});

self.addEventListener("message", (event) => {
  if (event.data && event.data.type === "SKIP_WAITING") self.skipWaiting();
});

function isStaticAsset(url) {
  return /^\/(css|js|i18n|assets)\//.test(url.pathname) || ["/manifest.json", "/offline.html", "/index.html"].includes(url.pathname);
}

async function networkFirstPublic(request) {
  const cache = await caches.open(PUBLIC_API_CACHE);
  try {
    const response = await fetch(request);
    if (response.ok) cache.put(request, response.clone());
    return response;
  } catch (error) {
    const cached = await cache.match(request);
    if (cached) return cached;
    throw error;
  }
}

async function cacheFirst(request) {
  const cache = await caches.open(STATIC_CACHE);
  const cached = await cache.match(request);
  if (cached) return cached;
  const response = await fetch(request);
  if (response.ok) cache.put(request, response.clone());
  return response;
}

async function navigationHandler(request) {
  try {
    const response = await fetch(request);
    const cache = await caches.open(STATIC_CACHE);
    if (response.ok && new URL(request.url).pathname === "/") cache.put("/index.html", response.clone());
    return response;
  } catch (error) {
    const cache = await caches.open(STATIC_CACHE);
    return (await cache.match("/index.html")) || (await cache.match("/offline.html")) || Response.error();
  }
}

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;

  if (request.mode === "navigate") {
    event.respondWith(navigationHandler(request));
    return;
  }
  if (url.pathname.startsWith("/api/")) {
    // Only public catalog GETs are cached; authenticated responses never enter the cache.
    if (/^\/api\/v1\/public\/(services|municipalities)/.test(url.pathname) && !url.pathname.includes("/logo") && !url.pathname.includes("/signature")) {
      event.respondWith(networkFirstPublic(request));
    }
    return;
  }
  if (url.pathname === "/sw.js") return;
  if (isStaticAsset(url)) {
    event.respondWith(cacheFirst(request).catch(() => caches.match(request).then((r) => r || Response.error())));
  }
});
