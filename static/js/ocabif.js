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

  // Formulaire d'annonce : limite et aperçu des photos choisies.
  var champPhotos = document.getElementById("photos");
  var apercu = document.getElementById("apercu-photos");
  if (champPhotos && apercu) {
    var formulaire = champPhotos.closest("form");
    var max = parseInt(formulaire.dataset.maxPhotos || "5", 10);
    var deja = formulaire.querySelectorAll(".photos-existantes input[type=checkbox]").length;
    champPhotos.addEventListener("change", function () {
      apercu.innerHTML = "";
      var fichiers = Array.prototype.slice.call(champPhotos.files);
      if (fichiers.length + deja > max) {
        window.alert("Maximum " + max + " photos par annonce.");
        champPhotos.value = "";
        return;
      }
      fichiers.forEach(function (f) {
        if (!f.type.startsWith("image/")) return;
        var li = document.createElement("li");
        var img = document.createElement("img");
        img.width = 96; img.height = 96; img.alt = "Aperçu";
        img.src = URL.createObjectURL(f);
        img.onload = function () { URL.revokeObjectURL(img.src); };
        li.appendChild(img);
        apercu.appendChild(li);
      });
    });
  }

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

// Inscription : villes filtrées par pays, champs « Autre » révélés à la demande.
(function () {
  "use strict";
  var pays = document.getElementById("id_pays");
  var ville = document.getElementById("id_ville");
  if (pays && ville) {
    var groupes = Array.prototype.slice.call(ville.getElementsByTagName("optgroup"));
    var filtrerVilles = function () {
      var choisi = pays.selectedIndex >= 0 ? pays.options[pays.selectedIndex].text : "";
      groupes.forEach(function (g) { g.hidden = pays.value !== "" && g.label !== choisi; });
    };
    pays.addEventListener("change", filtrerVilles);
    filtrerVilles();
  }
  [["id_ville", "id_ville_autre"], ["id_filiere", "id_filiere_autre"]].forEach(function (paire) {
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
