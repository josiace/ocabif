/* Ocabif — petits comportements, sans dépendance. Tout fonctionne aussi sans JavaScript. */
(function () {
  "use strict";

  // Filtres : repliés sur mobile, ouverts d'office sur grand écran.
  var filtres = document.getElementById("filtres");
  if (filtres && window.matchMedia("(min-width: 860px)").matches) filtres.open = true;

  // Galerie : un clic sur une miniature change la photo principale.
  var principale = document.getElementById("photo-principale");
  document.querySelectorAll("[data-photo]").forEach(function (lien) {
    lien.addEventListener("click", function (e) {
      if (!principale) return;
      e.preventDefault();
      principale.src = lien.dataset.photo;
      principale.alt = lien.dataset.alt || "";
    });
  });

  // Confirmation avant les actions sensibles (formulaires marqués data-confirmer).
  document.querySelectorAll("form[data-confirmer]").forEach(function (form) {
    form.addEventListener("submit", function (e) {
      if (!window.confirm(form.dataset.confirmer)) e.preventDefault();
    });
  });

  // État « envoi » : dès qu'un formulaire part vraiment, son bouton affiche une roue
  // (utile pendant l'envoi des photos). Ne se déclenche pas si la validation ou une
  // confirmation a annulé l'envoi.
  document.querySelectorAll("form").forEach(function (form) {
    form.addEventListener("submit", function (e) {
      if (e.defaultPrevented) return;
      var bouton = form.querySelector("button[type=submit], button:not([type])");
      if (bouton) bouton.setAttribute("data-envoi", "");
    });
  });

  // Publication express : validation côté navigateur, sans recharger la page (les photos
  // choisies sont conservées). Un champ invalide révèle le bloc « détails » ou le lieu.
  document.querySelectorAll("form[data-express]").forEach(function (form) {
    form.addEventListener("invalid", function (e) {
      var details = e.target.closest("details");
      if (details) details.open = true;
    }, true);
  });

  // Formulaire d'annonce : limite, aperçu et redimensionnement des photos choisies.
  // Avant l'envoi, chaque photo est redimensionnée dans le navigateur (côté le plus long
  // 1600 px, JPEG, orientation EXIF respectée) pour alléger l'upload mobile. En cas
  // d'échec (format exotique, API absente), le fichier original est envoyé tel quel.
  var champPhotos = document.getElementById("photos");
  var apercu = document.getElementById("apercu-photos");
  if (champPhotos && apercu) {
    var formulaire = champPhotos.closest("form");
    var max = parseInt(formulaire.dataset.maxPhotos || "5", 10);
    var deja = formulaire.querySelectorAll(".photos-existantes input[type=checkbox]").length;
    var COTE_MAX = 1600;
    var QUALITE_JPEG = 0.85;

    function charger_image(fichier) {
      if (window.createImageBitmap) return createImageBitmap(fichier, { imageOrientation: "from-image" });
      return new Promise(function (resoudre, rejeter) {
        var url = URL.createObjectURL(fichier);
        var img = new Image();
        img.onload = function () { URL.revokeObjectURL(url); resoudre(img); };
        img.onerror = function () { URL.revokeObjectURL(url); rejeter(new Error("image illisible")); };
        img.src = url;
      });
    }

    function redimensionner(fichier) {
      return charger_image(fichier).then(function (img) {
        if (Math.max(img.width, img.height) <= COTE_MAX) return fichier;
        var echelle = COTE_MAX / Math.max(img.width, img.height);
        var canevas = document.createElement("canvas");
        canevas.width = Math.round(img.width * echelle);
        canevas.height = Math.round(img.height * echelle);
        var contexte = canevas.getContext("2d");
        contexte.fillStyle = "#fff";
        contexte.fillRect(0, 0, canevas.width, canevas.height);
        contexte.drawImage(img, 0, 0, canevas.width, canevas.height);
        if (img.close) img.close();
        return new Promise(function (resoudre, rejeter) {
          canevas.toBlob(function (blob) {
            if (!blob) { rejeter(new Error("encodage impossible")); return; }
            var nom = fichier.name.replace(/\.[^.]+$/, "") + ".jpg";
            resoudre(new File([blob], nom, { type: "image/jpeg" }));
          }, "image/jpeg", QUALITE_JPEG);
        });
      });
    }

    function montrer_apercu() {
      apercu.innerHTML = "";
      Array.prototype.slice.call(champPhotos.files).forEach(function (f) {
        if (!f.type.startsWith("image/")) return;
        var li = document.createElement("li");
        var img = document.createElement("img");
        img.width = 96; img.height = 96; img.alt = "Aperçu";
        img.src = URL.createObjectURL(f);
        img.onload = function () { URL.revokeObjectURL(img.src); };
        li.appendChild(img);
        apercu.appendChild(li);
      });
    }

    champPhotos.addEventListener("change", function () {
      apercu.innerHTML = "";
      var fichiers = Array.prototype.slice.call(champPhotos.files);
      if (fichiers.length + deja > max) {
        window.alert("Maximum " + max + " photos par annonce.");
        champPhotos.value = "";
        return;
      }
      Promise.all(fichiers.map(function (f) {
        return redimensionner(f).catch(function () { return f; });
      })).then(function (resultat) {
        if (!window.DataTransfer) return;
        var transfert = new DataTransfer();
        resultat.forEach(function (f) { transfert.items.add(f); });
        champPhotos.files = transfert.files;
        montrer_apercu();
      }).catch(function () {});
    });
  }

  // Mot de passe : bouton « Afficher / Masquer ». Sans JavaScript, le champ reste masqué.
  document.querySelectorAll("[data-bascule-mdp]").forEach(function (bouton) {
    var champ = document.getElementById(bouton.getAttribute("aria-controls"));
    if (!champ) return;
    bouton.addEventListener("click", function () {
      var visible = champ.type === "text";
      champ.type = visible ? "password" : "text";
      bouton.textContent = visible ? "Afficher" : "Masquer";
      bouton.setAttribute("aria-pressed", visible ? "false" : "true");
    });
  });

  // Messagerie : rafraîchissement régulier (polling) toutes les 10 s, sans WebSocket.
  var fil = document.getElementById("fil");
  if (fil) {
    fil.scrollTop = fil.scrollHeight;
    var dernier = parseInt(fil.dataset.dernier || "0", 10);
    var ouverte = fil.dataset.ouverte === "1";
    var chargement = false;
    var actualiser = function () {
      if (chargement || document.hidden || !ouverte) return;
      chargement = true;
      fetch(fil.dataset.url + "?apres=" + dernier, { credentials: "same-origin", headers: { "X-Requested-With": "fetch" } })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (data) {
          if (!data) return;
          if (data.nombre > 0) {
            fil.insertAdjacentHTML("beforeend", data.html);
            dernier = data.dernier;
            fil.scrollTop = fil.scrollHeight;
          }
          ouverte = data.ouverte;
        })
        .catch(function () {})
        .then(function () { chargement = false; });
    };
    setInterval(actualiser, 10000);
    document.addEventListener("visibilitychange", actualiser);
  }
})();


/* Partage : copier le lien et partage natif du téléphone (Web Share API). Les liens WhatsApp, Telegram et Facebook sont de simples liens. */
(function () {
  "use strict";
  document.querySelectorAll("[data-partage]").forEach(function (bloc) {
    var donnees = { title: bloc.dataset.titre, text: bloc.dataset.texte, url: bloc.dataset.url };
    var copier = bloc.querySelector("[data-copier]");
    var natif = bloc.querySelector("[data-partage-natif]");

    function retour(bouton, texte) {
      var cible = bouton.querySelector("[data-copier-texte]");
      if (!cible) return;
      var avant = cible.textContent;
      cible.textContent = texte;
      setTimeout(function () { cible.textContent = avant; }, 2200);
    }
    function copieDeSecours() {
      var zone = document.createElement("textarea");
      zone.value = donnees.url;
      zone.setAttribute("readonly", "");
      zone.style.position = "fixed";
      zone.style.opacity = "0";
      document.body.appendChild(zone);
      zone.select();
      var ok = false;
      try { ok = document.execCommand("copy"); } catch (e) {}
      zone.remove();
      return ok;
    }
    if (copier) {
      copier.addEventListener("click", function () {
        if (navigator.clipboard && window.isSecureContext) {
          navigator.clipboard.writeText(donnees.url).then(function () { retour(copier, "Lien copié ✓"); }, function () {
            retour(copier, copieDeSecours() ? "Lien copié ✓" : "Copie impossible");
          });
        } else {
          retour(copier, copieDeSecours() ? "Lien copié ✓" : "Copie impossible");
        }
      });
    }
    if (natif && navigator.share) {
      natif.hidden = false;
      natif.addEventListener("click", function () {
        navigator.share(donnees).catch(function () {});
      });
    }
  });
})();

// Inscription : la filière n'est proposée qu'aux étudiants (sans JavaScript, le champ reste visible et validé côté serveur).
(function () {
  "use strict";
  var bloc = document.getElementById("bloc-filiere");
  if (!bloc) return;
  var radios = document.querySelectorAll('input[name="type_compte"]');
  var maj = function () {
    var choisi = document.querySelector('input[name="type_compte"]:checked');
    if (choisi) bloc.hidden = choisi.value !== "etudiant";
  };
  radios.forEach(function (r) { r.addEventListener("change", maj); });
  maj();
})();

// Lieux (inscription, annonce, je cherche) : les listes sont filtrées en reconstruisant les
// options (jamais par un attribut hidden sur les optgroups) ; sans JavaScript, toutes les
// options restent visibles et le serveur valide la cohérence pays/ville/quartier.
(function () {
  "use strict";
  var script = document.getElementById("donnees-lieux");
  var pays = document.getElementById("id_pays");
  var ville = document.getElementById("id_ville");
  var quartier = document.getElementById("id_quartier");
  if (!script || !pays || !ville) return;
  var arbres;
  try { arbres = JSON.parse(script.textContent); } catch (e) { return; }

  function arbreDe(code) {
    for (var i = 0; i < arbres.length; i++) if (arbres[i].code === code) return arbres[i];
    return null;
  }
  function villeDe(id) {
    id = String(id);
    for (var i = 0; i < arbres.length; i++) {
      var villes = arbres[i].villes;
      for (var j = 0; j < villes.length; j++) if (String(villes[j].id) === id) return villes[j];
    }
    return null;
  }
  function remplir(select, groupes) {
    var valeur = select.value;
    select.innerHTML = "";
    var vide = document.createElement("option");
    vide.value = ""; vide.textContent = "Choisir…";
    select.appendChild(vide);
    groupes.forEach(function (g) {
      var og = document.createElement("optgroup");
      og.label = g[0];
      g[1].forEach(function (paire) {
        var o = document.createElement("option");
        o.value = paire[0]; o.textContent = paire[1];
        og.appendChild(o);
      });
      select.appendChild(og);
    });
    var autre = document.createElement("option");
    autre.value = "autre"; autre.textContent = "Autre (ajouter…)";
    select.appendChild(autre);
    select.value = valeur;
    if (select.value !== valeur) select.value = "";
  }
  function majVilles() {
    var arbre = arbreDe(pays.value);
    remplir(ville, arbre ? [[arbre.nom, arbre.villes.map(function (v) { return [String(v.id), v.nom]; })]] : []);
    majQuartiers();
  }
  function majQuartiers() {
    if (!quartier) return;
    var v = villeDe(ville.value);
    var options = v ? v.quartiers.map(function (q) { return [String(q.id), q.nom]; }) : [];
    remplir(quartier, v ? [[v.nom, options]] : []);
    quartier.dispatchEvent(new Event("change"));
  }
  pays.addEventListener("change", majVilles);
  ville.addEventListener("change", majQuartiers);
  majVilles();
})();

// Champs « Autre » : révélés à la demande (visibles par défaut, donc utilisables sans JavaScript).
(function () {
  "use strict";
  [["id_ville", "id_ville_autre"], ["id_quartier", "id_quartier_autre"], ["id_filiere", "id_filiere_autre"]].forEach(function (paire) {
    var select = document.getElementById(paire[0]);
    var bloc = document.querySelector('[data-autre-de="' + paire[0] + '"]');
    if (!select || !bloc) return;
    var maj = function () { bloc.hidden = select.value !== "autre"; };
    select.addEventListener("change", maj);
    maj();
  });
})();

// Devise d'affichage : choix mémorisé dans un cookie, rechargement immédiat.
(function () {
  "use strict";
  var choix = document.getElementById("choix-devise");
  if (!choix) return;
  choix.addEventListener("change", function () {
    document.cookie = "ocdevise=" + encodeURIComponent(choix.value) + ";path=/;max-age=31536000;samesite=Lax";
    location.reload();
  });
})();

// Intro de bienvenue : une seule fois par navigateur, un clic ou la touche Échap l'interrompt.
(function () {
  "use strict";
  var intro = document.getElementById("intro");
  if (!intro) return;
  if (window.localStorage.getItem("ocabif-intro")) return;
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  window.localStorage.setItem("ocabif-intro", "1");
  intro.hidden = false;
  document.body.classList.add("intro-active");
  var fermer = function () {
    intro.hidden = true;
    document.body.classList.remove("intro-active");
  };
  intro.addEventListener("click", fermer);
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") fermer();
  });
  setTimeout(fermer, 4000);
})();
