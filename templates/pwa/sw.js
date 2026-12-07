/* Ocabif — service worker (version {{ VERSION }}). Généré par pwa/views.py.
   Règles de sécurité : on ne garde JAMAIS de pages privées (compte, messages, gestion…), ni de requêtes POST,
   ni de réponse marquée « no-store ». Seules les pages publiques signalées par le serveur
   (en-tête X-Ocabif-Hors-Ligne) sont conservées, pour être relues sans connexion. */
"use strict";

const VERSION = "{{ VERSION }}";
const C_BASE = "ocabif-base-" + VERSION;      // coquille : CSS, polices, icônes, page hors ligne
const C_PAGES = "ocabif-pages-" + VERSION;    // pages publiques déjà visitées
const C_IMAGES = "ocabif-images-" + VERSION;  // photos d'annonces déjà vues
const PRECACHE = {{ PRECACHE|safe }};
const PAGE_HORS_LIGNE = "{{ PAGE_HORS_LIGNE }}";
const PAGE_DEMARRAGE = "{{ PAGE_DEMARRAGE }}";
const STATIC_URL = {{ STATIC_URL|safe }};
const MEDIA_URL = {{ MEDIA_URL|safe }};
const MAX_PAGES = 40;
const MAX_IMAGES = 80;
const DELAI_RESEAU = 3500; // ms : au-delà, on affiche la copie gardée (réseau lent)
const DELAI_DEMARRAGE = 6000; // ms : sans copie gardée, au-delà on affiche l'écran de démarrage (serveur peut-être endormi)

self.addEventListener("install", function (event) {
  event.waitUntil(
    caches.open(C_BASE).then(function (cache) {
      return cache.addAll(PRECACHE.concat([PAGE_HORS_LIGNE, PAGE_DEMARRAGE]));
    })
  );
  // Pas de skipWaiting automatique : la page propose « Actualiser » (message SKIP_WAITING).
});

self.addEventListener("activate", function (event) {
  event.waitUntil(
    caches.keys().then(function (noms) {
      return Promise.all(noms.filter(function (n) {
        return n.indexOf("ocabif-") === 0 && [C_BASE, C_PAGES, C_IMAGES].indexOf(n) === -1;
      }).map(function (n) { return caches.delete(n); }));
    }).then(function () { return self.clients.claim(); })
  );
});

self.addEventListener("message", function (event) {
  const type = event.data && event.data.type;
  if (type === "SKIP_WAITING") self.skipWaiting();
  // À la déconnexion : on oublie toutes les pages gardées (téléphone partagé).
  if (type === "VIDER_PAGES") event.waitUntil(caches.delete(C_PAGES));
});

function limiter(nomCache, max) {
  return caches.open(nomCache).then(function (cache) {
    return cache.keys().then(function (cles) {
      if (cles.length <= max) return;
      return cache.delete(cles[0]).then(function () { return limiter(nomCache, max); });
    });
  });
}

function pageGardable(reponse) {
  if (!reponse || reponse.status !== 200 || reponse.type !== "basic") return false;
  if (reponse.headers.get("X-Ocabif-Hors-Ligne") !== "1") return false;
  const cc = (reponse.headers.get("Cache-Control") || "").toLowerCase();
  return cc.indexOf("no-store") === -1 && cc.indexOf("private") === -1;
}

// Pages : le réseau d'abord (contenu frais), la copie gardée si le réseau est lent ou absent.
// Sans copie gardée : après DELAI_DEMARRAGE, écran de démarrage (le serveur se réveille peut-être),
// qui retente toute seule et recharge la page dès que le serveur répond.
function repondrePage(event) {
  const requete = event.request;
  const reseau = fetch(requete).then(function (reponse) {
    if (pageGardable(reponse)) {
      const copie = reponse.clone();
      event.waitUntil(
        caches.open(C_PAGES).then(function (c) { return c.put(requete, copie); }).then(function () { return limiter(C_PAGES, MAX_PAGES); })
      );
    }
    return reponse;
  });
  reseau.catch(function () {}); // rejet géré plus bas si la course est encore en cours
  const gardee = caches.open(C_PAGES).then(function (c) { return c.match(requete); });
  const demarrage = caches.open(C_BASE).then(function (c) { return c.match(PAGE_DEMARRAGE); });
  const delai = new Promise(function (resolve) { setTimeout(resolve, DELAI_RESEAU, null); });
  const delaiDemarrage = new Promise(function (resolve) { setTimeout(resolve, DELAI_DEMARRAGE); });

  return gardee.then(function (copie) {
    // Copie dispo : on laisse 3,5 s au réseau, sinon on la sert. Sans copie : 6 s de réseau, puis l'écran de démarrage.
    const attente = copie
      ? delai.then(function () { return copie; })
      : delaiDemarrage.then(function () { return demarrage; });
    const course = Promise.race([reseau, attente]);
    return course.catch(function () {
      return copie || caches.open(C_BASE).then(function (c) { return c.match(PAGE_HORS_LIGNE); });
    });
  });
}

// Fichiers statiques : copie gardée tout de suite, mise à jour en arrière-plan.
function repondreStatique(event) {
  const requete = event.request;
  return caches.open(C_BASE).then(function (cache) {
    return cache.match(requete).then(function (copie) {
      const reseau = fetch(requete).then(function (reponse) {
        if (reponse && reponse.status === 200 && reponse.type === "basic") cache.put(requete, reponse.clone());
        return reponse;
      });
      if (copie) { event.waitUntil(reseau.catch(function () {})); return copie; }
      return reseau;
    });
  });
}

// Photos d'annonces : la copie gardée d'abord (les photos ne changent pas), plafonnées en nombre.
function repondreImage(event) {
  const requete = event.request;
  return caches.open(C_IMAGES).then(function (cache) {
    return cache.match(requete).then(function (copie) {
      if (copie) return copie;
      return fetch(requete).then(function (reponse) {
        if (reponse && reponse.status === 200 && reponse.type === "basic") {
          event.waitUntil(cache.put(requete, reponse.clone()).then(function () { return limiter(C_IMAGES, MAX_IMAGES); }));
        }
        return reponse;
      });
    });
  });
}

self.addEventListener("fetch", function (event) {
  const requete = event.request;
  if (requete.method !== "GET") return;               // jamais de POST (formulaires, messages, avis…)
  const url = new URL(requete.url);
  if (url.origin !== self.location.origin) return;     // rien d'externe
  if (requete.headers.has("range")) return;

  if (requete.mode === "navigate") { event.respondWith(repondrePage(event)); return; }
  if (url.pathname.indexOf(STATIC_URL) === 0) { event.respondWith(repondreStatique(event)); return; }
  if (url.pathname.indexOf(MEDIA_URL) === 0) { event.respondWith(repondreImage(event)); return; }
  // Tout le reste (ex. rafraîchissement de la messagerie) passe directement par le réseau.
});
