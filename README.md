# Ocabif

Petites annonces d'occasion entre **étudiants vérifiés**, du Mali et d'ailleurs. À l'inscription : pays, ville et filière (les villes et filières ajoutées via « Autre » rejoignent la liste pour tous). Django 6, SQLite en local, PostgreSQL en production.

## Démarrer

> En local, définir d'abord DEBUG=1. Mise en ligne : voir DEPLOIEMENT.md.

```bash
pip install -r requirements.txt
python manage.py migrate
python manage.py init_categories      # catégories de départ (idempotent)
python manage.py seed_demo            # facultatif : comptes et annonces de démo (DEBUG uniquement)
python manage.py createsuperuser      # compte équipe (is_staff) pour la gestion
python manage.py runserver
```

Comptes de démo : `demo.vendeur@example.com` / `demo.acheteur@example.com` — mot de passe `demo-ocabif-2026`.
En développement, le code SMS s'affiche dans la console du serveur (et dans un message « mode test »).

Tests : `python manage.py test` (125 tests, ~4 s).

## Architecture

| App | Rôle |
|---|---|
| `comptes` | Inscription, vérification (SMS + carte d'étudiant), profils publics, signalements, **espace équipe `/gestion/`** (validations, signalements, alertes, suspensions) |
| `annonces` | Catégories, annonces (brouillon / en ligne / vendue / suspendue), photos WebP, recherche, SEO (sitemap, robots, JSON-LD) |
| `messagerie` | Une conversation par (annonce, acheteur), messages, non-lus, e-mail de notification, rafraîchissement toutes les 10 s |
| `avis` | Ventes (opérations atomiques) et avis **à l'aveugle** réciproques |
| `pub` | Cartes de promotion croisée de vos autres projets, avec compteur de clics |
| `demandes` | **« Je cherche »** : annonces de recherche (budget, lieu, expiration), propositions des vendeurs, aperçu de partage |
| `pwa` | Manifeste (`/manifest.webmanifest`), service worker (`/sw.js`), page hors ligne (`/hors-ligne/`), écran de démarrage (`/demarrage/`) affiché pendant le réveil du serveur |

## Règles métier (décidées pour la V1)

- **Un seul type de compte** : tout le monde peut acheter et vendre ; tous sont vérifiés.
- **Vérification** : téléphone (code SMS à 6 chiffres, 10 min, 5 essais, 1 envoi/min) puis carte d'étudiant validée à la main. **La photo est supprimée dès la validation** ; elle est stockée dans `private/` (jamais servie publiquement) et visible uniquement du staff.
- **Compte en attente** : peut parcourir et préparer des **brouillons**, mais ni publier, ni contacter, ni noter.
- **Publier** : compte vérifié + au moins 1 photo (5 max, converties en WebP ≈1200 px). Deux modes au clic sur « Vendre » : **express** (`/annonces/express/` — photo, titre, prix ; catégorie déduite du titre, description rédigée automatiquement, lieu replié car prérempli) et **complet** (formulaire détaillé). La description est facultative dans les deux : un texte correct est généré si elle est vide. « ➕ Publier un autre objet du même type » sur la page de succès reprend catégorie, état et lieu de la précédente.
- **Vente** : le vendeur choisit l'acheteur parmi ceux qui ont discuté (ou « vendu ailleurs »). Une seule transaction : annonce → vendue, vente créée, **autres conversations fermées** avec message automatique. Annulation possible : l'annonce repasse en ligne, les autres acheteurs peuvent *choisir* de reprendre la discussion.
- **Avis** : uniquement après une vente confirmée, dans les deux sens, 30 jours maximum. Invisibles jusqu'à ce que **les deux aient noté ou que 7 jours soient passés** (anti-représailles).
- **Modération** : le système alerte (moyenne < 3,0 après 5 avis, ou 3 signalements de personnes différentes), **l'humain décide** : avertissement puis suspension réversible (annonces mises en pause, lecture seule).

## « Je cherche » et partage

- **Je cherche** : un membre vérifié publie ce qu'il veut acheter (titre, catégorie, description, budget facultatif, lieu). Page publique `/je-cherche/`, indexable ; recherche et catégorie en `noindex`. Durée 60 jours (`DEMANDE_DUREE_JOURS`), 5 recherches en cours au maximum par membre (`DEMANDES_ACTIVES_MAX`) ; « J'ai trouvé », « Relancer », « Supprimer » dans `/mes-demandes/`.
- **Répondre** : un vendeur vérifié clique « Proposer cet objet » et choisit une de ses annonces en ligne ; cela ouvre une conversation normale avec l'auteur (la vente et les avis fonctionnent ensuite comme d'habitude). Une proposition par couple (recherche, annonce).
- **Mise en relation automatique** : après publication, le vendeur voit les recherches en cours de la même catégorie qui ressemblent à son objet ; une recherche sans résultat propose « Publier une recherche ».
- **Modération** : signalement possible, suspension par l'équipe, suspension du compte = recherches en pause.
- **Partage** : boutons WhatsApp, Telegram, Facebook, « Copier le lien » et partage natif du téléphone sur les annonces, les recherches et les pages de succès. Les liens portent `utm_source` pour mesurer les visites venues du partage.
- **Aperçu de partage** : `/annonces/<id>/apercu.jpg` et `/je-cherche/<id>/apercu.jpg` génèrent une image JPEG 1200×630 (photo, prix, titre) utilisée comme `og:image` ; les autres pages utilisent `static/img/og-default.png` (régénérable avec `python tools/generer_og.py`). Le fichier `static/fonts/…ttf` sert uniquement à dessiner ces images (même police que le site, licence OFL).

## SEO

- URL : `/annonces/<titre>-<ville>-<id>/` ; un mauvais slug redirige en **301** vers l'URL canonique.
- `<title>`, meta description, `canonical`, Open Graph, JSON-LD `Product` + `BreadcrumbList`, `WebSite` avec SearchAction.
- Pages de catégorie indexables avec texte d'intro (éditable dans l'admin) ; **pages filtrées en `noindex,follow`**.
- Annonces vendues : restent en ligne avec bandeau « Vendu » (`SoldOut`), absentes du sitemap.
- Messagerie, compte, gestion, profils : `X-Robots-Tag: noindex` + `Disallow` dans `robots.txt`.
- `/sitemap.xml` (pages, catégories, annonces en ligne), polices système, images WebP + `lazy`.
- Flux Atom `/annonces/flux.xml` (20 dernières annonces), déclaré dans le `<head>` (`rel="alternate"`).
- JSON-LD `ItemList` sur les pages de liste et de catégorie, `Organization` + `WebSite` sur l'accueil.
- `/llms.txt` : description du site pour les assistants IA (ChatGPT, Perplexity, Claude…), avec les pages publiques et les catégories. Page « À propos » indexable (listée au sitemap et liée au pied de page). Les crawlers d'IA suivent le groupe `*` de `robots.txt` : pages publiques autorisées, espaces privés interdits.

## Variables d'environnement (production)

| Variable | Rôle |
|---|---|
| `DEBUG=0`, `SECRET_KEY`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` | Base Django |
| `DATABASE_URL` | PostgreSQL (ex. Render / Supabase) |
| `SITE_URL` | URL publique (`https://…`), utilisée par sitemap, canonical, e-mails |
| `MEDIA_ROOT`, `PRIVATE_ROOT` | Dossiers **persistants** (disque Render) pour photos publiques et cartes |
| `SERVE_MEDIA=1` | Django sert les photos (OK pour un MVP ; préférez un stockage objet/CDN ensuite) |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` | SMTP (sinon : console) |
| `SMS_BACKEND` | Chemin d'une fonction `f(numero, message)` (voir `comptes/sms.py`) |
| `CONTACT_EMAIL` | Adresse de contact affichée |

Commande de démarrage : `gunicorn config.wsgi` ; build : `pip install -r requirements.txt && python manage.py collectstatic --noinput && python manage.py migrate`.

**Tâche planifiée à créer (cron quotidien)** : `python manage.py reveler_avis` — rend visibles les avis dont le délai de 7 jours est écoulé.

## Avant le lancement public

1. **Brancher un vrai fournisseur de SMS** (sinon personne ne peut vérifier son téléphone en production).
2. Configurer un SMTP et un disque persistant pour `MEDIA_ROOT` / `PRIVATE_ROOT`.
3. Faire relire `conditions` et `confidentialite` (textes de départ) — conformité à la loi malienne sur les données personnelles.
4. Ajouter vos cartes projet (Condimat, Sabif…) dans l'admin → *Cartes projets*.
5. Compléter l'introduction SEO de chaque catégorie (admin → *Catégories*).

## Design

Identité inspirée du Mali : **indigo** des tissus teints + **or**, motif géométrique de type bogolan (CSS, `--motif`). Mobile d'abord : barre d'onglets en bas avec bouton « Vendre » central, barre de contact collante sur les fiches, filtres repliables, bandeau de progression de vérification, mode sombre automatique.
Tout est local (aucun appel externe) : police de titres **Bricolage Grotesque** (`static/fonts`, licence SIL OFL, voir le fichier de licence), icônes **Lucide** (licence ISC) intégrées en sprite SVG (`templates/partials/icones.html`), texte courant en police système.
Les couleurs et rayons se changent dans les variables en tête de `static/css/ocabif.css`.

## PWA (Progressive Web App : site installable)

- **Installable** : manifeste + icônes (`static/icons`, régénérables avec `python tools/generer_icones.py`), bouton « Installer l'application » dans le pied de page, invitation à la 2e visite (Android/Chrome) et mode d'emploi pour Safari iPhone. Le HTTPS est obligatoire en production (Render le fournit).
- **Hors ligne, par sécurité** : seules les pages **publiques** (accueil, listes, fiches, pages d'information) et les photos déjà vues sont gardées. Le serveur autorise chaque page via l'en-tête `X-Ocabif-Hors-Ligne` (jamais pour compte, messages, gestion, pages avec message flash). Aucune requête POST n'est interceptée. À la déconnexion, les pages gardées sont effacées (téléphone partagé).
- **Réseau lent** : réseau d'abord, copie gardée après 3,5 s.
- **Mises à jour** : la version du cache dépend du contenu de `ocabif.css`/`ocabif.js` ; un message propose « Actualiser ». `PWA_VERSION` (variable d'environnement) force une mise à jour.
- SEO inchangé : `sw.js`, manifeste et page hors ligne sont en `noindex`.

## Idées pour la suite

Notifications push (Web Push) et Bot Telegram, favoris, paiement Mobile Money / escrow (voir Escrow Mali), recherche plein texte PostgreSQL, statistiques (catégories, prix, délais de vente) à partir des champs `vues`, `date_publication`, `date_vente`.

## Vérification du téléphone par message entrant (WhatsApp / SMS, sans API)

1. Dans `/admin/` → **Numéros de vérification**, ajoutez vos numéros : type (WhatsApp ou SMS), opérateur (Orange, Malitel), numéro. Changer de numéro = modifier la ligne ; « actif » le retire du site.
2. Le membre clique « Obtenir mon code » (`OCA-123456`, valable 24 h, 5 demandes/jour max), puis choisit le bouton Orange ou Malitel, WhatsApp ou SMS : le message arrive pré-écrit.
3. Vous ouvrez `/gestion/telephones/` (recherche par code ou numéro), vérifiez dans WhatsApp Business / la boîte SMS que le code vient bien du numéro indiqué, puis cliquez « Message reçu : confirmer ».
4. Le code SMS automatique n'apparaît que si `SMS_BACKEND` pointe vers un vrai fournisseur (ou en DEBUG).

À tester sur de vrais téléphones : le lien `sms:<numéro>?&body=…` (Android et iPhone).
