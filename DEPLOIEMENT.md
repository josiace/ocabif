# Déploiement (Neon + Render)

## Neon (base de données et stockage)

1. Créez le projet **ocabif** (région Francfort). Deux espaces de stockage : **annonces** (public) et **cartes-etudiants** (privé).
2. Bouton **Connect** : copiez l'adresse « pooled » dans la variable `DATABASE_URL`.
3. Onglet **Storage** : récupérez `AWS_ENDPOINT_URL_S3`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` et `AWS_REGION`.

## Render (hébergement)

1. **New > Blueprint**, choisissez le dépôt, puis saisissez les variables demandées (celles marquées `sync: false` dans `render.yaml`).

## Premier compte équipe

1. Ajoutez temporairement `DJANGO_SUPERUSER_USERNAME` (e-mail en minuscules), `DJANGO_SUPERUSER_EMAIL` et `DJANGO_SUPERUSER_PASSWORD` aux variables d'environnement.
2. Déployez : le compte est créé pendant le build.
3. Supprimez ensuite `DJANGO_SUPERUSER_PASSWORD` des variables.

## Développement local

Définissez `DEBUG=1` avant de lancer le serveur.

## Pas encore réglé

Envoi d'e-mails (`EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`) : pour l'instant, console uniquement.

## Changer de domaine plus tard (ex. `ocabif.onrender.com` → `ocabif.ml`)

1. Acheter le domaine, puis dans Render : **Settings > Custom Domains**, ajouter le nouveau domaine et suivre la configuration DNS chez le registrar.
2. Mettre à jour les variables d'environnement : `SITE_URL` (nouvelle URL), `ALLOWED_HOSTS` et `CSRF_TRUSTED_ORIGINS` (nouveau domaine). Tout le reste (canonical, sitemap, JSON-LD, e-mails, aperçus) en découle automatiquement.
3. Garder l'ancien sous-domaine Render actif et, si possible, le faire rediriger en **301** page par page vers le nouveau domaine (Render ne redirige pas tout seul : un middleware ou la règle de redirection du registrar peut le faire). Ne pas le supprimer tout de suite : les moteurs mettent des semaines à transférer les signaux.
4. Dans la Google Search Console : valider le nouveau domaine (définir `GOOGLE_SITE_VERIFICATION`, la balise meta est alors ajoutée à toutes les pages), puis utiliser l'outil **Changement d'adresse** et soumettre le nouveau `sitemap.xml`.
