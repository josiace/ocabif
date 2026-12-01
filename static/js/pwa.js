/* Ocabif — PWA : enregistrement du service worker, mises à jour, installation, état hors ligne.
   Le site fonctionne exactement pareil sans ce fichier. */
(function () {
  "use strict";

  var DEUX_SEMAINES = 14 * 24 * 3600 * 1000;
  var lire = function (cle) { try { return window.localStorage.getItem(cle); } catch (e) { return null; } };
  var ecrire = function (cle, val) { try { window.localStorage.setItem(cle, val); } catch (e) {} };

  var enModeApp = (window.matchMedia && window.matchMedia("(display-mode: standalone)").matches) || window.navigator.standalone === true;
  var visites = parseInt(lire("ocabif.visites") || "0", 10) + 1;
  ecrire("ocabif.visites", String(visites));

  // ---- Petite notification en bas d'écran (au-dessus de la barre d'onglets) ----
  var zone = null;
  function creerZone() {
    if (zone) return zone;
    zone = document.createElement("div");
    zone.className = "pwa-zone";
    zone.setAttribute("aria-live", "polite");
    document.body.appendChild(zone);
    return zone;
  }
  function notification(id, texte, actions) {
    var existante = document.getElementById(id);
    if (existante) existante.remove();
    var boite = document.createElement("div");
    boite.className = "pwa-toast";
    boite.id = id;
    boite.setAttribute("role", "status");
    var p = document.createElement("p");
    p.textContent = texte;
    boite.appendChild(p);
    var rangee = document.createElement("div");
    rangee.className = "pwa-actions";
    actions.forEach(function (a) {
      var b = document.createElement("button");
      b.type = "button";
      b.className = a.principal ? "btn btn-accent btn-petit" : "btn btn-clair btn-petit";
      b.textContent = a.libelle;
      b.addEventListener("click", function () { boite.remove(); a.action(); });
      rangee.appendChild(b);
    });
    boite.appendChild(rangee);
    creerZone().appendChild(boite);
    return boite;
  }

  // ---- Service worker + mises à jour ----
  var urlSW = (document.currentScript && document.currentScript.dataset.sw) || "/sw.js";
  if ("serviceWorker" in navigator) {
    var rechargement = false;
    navigator.serviceWorker.addEventListener("controllerchange", function () {
      if (rechargement) return;
      rechargement = true;
      window.location.reload();
    });
    window.addEventListener("load", function () {
      navigator.serviceWorker.register(urlSW, { scope: "/" }).then(function (reg) {
        function proposerMiseAJour(worker) {
          notification("pwa-maj", "Une nouvelle version d'Ocabif est prête.", [
            { libelle: "Actualiser", principal: true, action: function () { worker.postMessage({ type: "SKIP_WAITING" }); } },
            { libelle: "Plus tard", action: function () {} }
          ]);
        }
        if (reg.waiting && navigator.serviceWorker.controller) proposerMiseAJour(reg.waiting);
        reg.addEventListener("updatefound", function () {
          var nouveau = reg.installing;
          if (!nouveau) return;
          nouveau.addEventListener("statechange", function () {
            if (nouveau.state === "installed" && navigator.serviceWorker.controller) proposerMiseAJour(nouveau);
          });
        });
        // Vérifie régulièrement s'il y a une nouvelle version (app ouverte longtemps).
        setInterval(function () { reg.update().catch(function () {}); }, 60 * 60 * 1000);
      }).catch(function () {});
    });

    // Déconnexion : le service worker oublie les pages gardées (téléphone partagé).
    document.querySelectorAll("form[data-vider-cache]").forEach(function (form) {
      form.addEventListener("submit", function () {
        if (navigator.serviceWorker.controller) navigator.serviceWorker.controller.postMessage({ type: "VIDER_PAGES" });
      });
    });
  }

  // ---- Installation ----
  var invite = null;
  var boutonsInstaller = document.querySelectorAll("[data-installer]");
  var refuse = function () { var t = parseInt(lire("ocabif.install.refus") || "0", 10); return t && Date.now() - t < DEUX_SEMAINES; };

  function installer() {
    if (!invite) return;
    invite.prompt();
    invite.userChoice.then(function (choix) {
      if (choix.outcome !== "accepted") ecrire("ocabif.install.refus", String(Date.now()));
      invite = null;
      boutonsInstaller.forEach(function (b) { b.hidden = true; });
    });
  }
  boutonsInstaller.forEach(function (b) { b.addEventListener("click", installer); });

  window.addEventListener("beforeinstallprompt", function (e) {
    e.preventDefault();
    invite = e;
    boutonsInstaller.forEach(function (b) { b.hidden = false; });
    if (visites >= 2 && !refuse()) {
      notification("pwa-installer", "Installez Ocabif sur votre téléphone : accès direct depuis l'écran d'accueil, sans rien télécharger.", [
        { libelle: "Installer", principal: true, action: installer },
        { libelle: "Non merci", action: function () { ecrire("ocabif.install.refus", String(Date.now())); } }
      ]);
    }
  });
  window.addEventListener("appinstalled", function () {
    invite = null;
    boutonsInstaller.forEach(function (b) { b.hidden = true; });
    var t = document.getElementById("pwa-installer"); if (t) t.remove();
  });

  // iPhone / iPad : pas d'invite automatique, on explique le geste (Safari uniquement).
  var ua = window.navigator.userAgent;
  var ios = /iphone|ipad|ipod/i.test(ua) && !/crios|fxios|edgios/i.test(ua);
  if (ios && !enModeApp && visites >= 2 && !refuse()) {
    notification("pwa-ios", "Pour installer Ocabif : touchez le bouton Partager de Safari, puis « Sur l'écran d'accueil ».", [
      { libelle: "Compris", principal: true, action: function () { ecrire("ocabif.install.refus", String(Date.now())); } }
    ]);
  }

  // ---- Hors ligne ----
  var banniere = null;
  function majReseau() {
    if (!navigator.onLine) {
      if (banniere) return;
      banniere = document.createElement("p");
      banniere.className = "pwa-hors-ligne";
      banniere.setAttribute("role", "status");
      banniere.textContent = "Vous êtes hors ligne. Les pages déjà consultées restent disponibles.";
      document.body.insertBefore(banniere, document.body.firstChild);
    } else if (banniere) {
      banniere.remove();
      banniere = null;
    }
  }
  window.addEventListener("online", majReseau);
  window.addEventListener("offline", majReseau);
  majReseau();
})();
