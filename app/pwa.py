"""PWA support — manifest, service worker, offline fallback.

Every URL emitted by these routes is built at request time from
request.script_root so the app works behind any reverse-proxy prefix
(e.g. /health2) without configuration.
"""
from __future__ import annotations

import json

from flask import Blueprint, Response, render_template_string, request, url_for

bp = Blueprint("pwa", __name__, url_prefix="")

CACHE_VERSION = "health-v1"

# ---------------------------------------------------------------------------
# manifest.webmanifest
# ---------------------------------------------------------------------------

@bp.route("/manifest.webmanifest")
def manifest():
    prefix = request.script_root or ""
    data = {
        "name": "Health Tracker",
        "short_name": "Health",
        "start_url": prefix + "/",
        "scope": prefix + "/",
        "display": "standalone",
        "background_color": "#1F4349",
        "theme_color": "#1F4349",
        "orientation": "portrait",
        "icons": [
            {
                "src": url_for("static", filename="icon-192.png"),
                "sizes": "192x192",
                "type": "image/png",
                "purpose": "any",
            },
            {
                "src": url_for("static", filename="icon-512.png"),
                "sizes": "512x512",
                "type": "image/png",
                "purpose": "any",
            },
            {
                "src": url_for("static", filename="icon-512-maskable.png"),
                "sizes": "512x512",
                "type": "image/png",
                "purpose": "maskable",
            },
        ],
    }
    return Response(
        json.dumps(data, indent=2),
        mimetype="application/manifest+json",
    )


# ---------------------------------------------------------------------------
# Service worker — rendered through Flask so the prefix is baked in.
# ---------------------------------------------------------------------------

_SW_TEMPLATE = r"""
// {{ cache_version }} — bump CACHE_VERSION in pwa.py to invalidate.
const CACHE = '{{ cache_version }}';
const PREFIX = '{{ prefix }}';
const OFFLINE_URL = PREFIX + '/offline';

// Only static assets that rarely change.  Everything else is network-first.
const PRECACHE = [
  OFFLINE_URL,
  PREFIX + '/static/icon-192.png',
  PREFIX + '/static/icon-512.png',
];

// --- Install: seed the cache ---
self.addEventListener('install', e => {
  e.waitUntil(
    caches.open(CACHE)
      .then(c => c.addAll(PRECACHE))
      .then(() => self.skipWaiting())
  );
});

// --- Activate: purge old caches ---
self.addEventListener('activate', e => {
  e.waitUntil(
    caches.keys().then(keys =>
      Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k)))
    ).then(() => self.clients.claim())
  );
});

// --- Fetch strategy ---
function isStatic(url) {
  return url.pathname.startsWith(PREFIX + '/static/');
}

function isSensitive(url) {
  // Personal health data must never be persisted to disk on the device.
  return url.pathname.startsWith(PREFIX + '/admin/') ||
         url.pathname.startsWith(PREFIX + '/admin') ||
         url.pathname.startsWith(PREFIX + '/labs/') ||
         url.pathname.startsWith(PREFIX + '/labs');
}

function isApi(url) {
  return url.pathname.startsWith(PREFIX + '/api/');
}

self.addEventListener('fetch', e => {
  const url = new URL(e.request.url);

  // Never intercept cross-origin or sensitive routes.
  if (url.origin !== self.location.origin) return;
  if (isSensitive(url)) return;

  // Cache-first for versioned static assets (icons, css, js bundles).
  if (isStatic(url)) {
    e.respondWith(
      caches.match(e.request).then(cached => cached || fetch(e.request).then(resp => {
        const clone = resp.clone();
        caches.open(CACHE).then(c => c.put(e.request, clone));
        return resp;
      }))
    );
    return;
  }

  // Network-first for API calls — never serve stale user data.
  if (isApi(url)) {
    e.respondWith(
      fetch(e.request).catch(() => caches.match(e.request))
    );
    return;
  }

  // Network-first for navigation (HTML pages).  Offline fallback on failure.
  if (e.request.mode === 'navigate') {
    e.respondWith(
      fetch(e.request).catch(() => caches.match(OFFLINE_URL))
    );
    return;
  }

  // Everything else: network with silent cache fallback.
  e.respondWith(
    fetch(e.request).catch(() => caches.match(e.request))
  );
});
"""


@bp.route("/sw.js")
def service_worker():
    prefix = request.script_root or ""
    js = render_template_string(
        _SW_TEMPLATE,
        prefix=prefix,
        cache_version=CACHE_VERSION,
    )
    return Response(
        js,
        mimetype="application/javascript",
        headers={"Cache-Control": "no-cache"},
    )


# ---------------------------------------------------------------------------
# Offline fallback
# ---------------------------------------------------------------------------

_OFFLINE_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Offline</title>
<style>
*{margin:0;padding:0;box-sizing:border-box}
body{font-family:Georgia,'Times New Roman',serif;background:#1F4349;color:#F7F0E3;
     min-height:100vh;display:flex;align-items:center;justify-content:center;text-align:center;padding:24px}
h1{font-size:24px;margin-bottom:12px}
p{color:#b8b0a3;font-family:-apple-system,sans-serif;font-size:15px;line-height:1.6;max-width:360px}
button{margin-top:20px;padding:12px 28px;background:#C8922A;color:#1F4349;border:none;
       border-radius:8px;font-weight:600;font-size:15px;cursor:pointer;font-family:-apple-system,sans-serif}
button:hover{background:#daa83a}
</style>
</head>
<body>
<div>
  <h1>You're offline</h1>
  <p>Health Tracker needs an internet connection to load your data safely. Please reconnect and try again.</p>
  <button onclick="location.reload()">Retry</button>
</div>
</body>
</html>
"""


@bp.route("/offline")
def offline():
    return _OFFLINE_HTML
