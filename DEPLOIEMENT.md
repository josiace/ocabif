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
