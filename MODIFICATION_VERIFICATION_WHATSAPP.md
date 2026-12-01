# OCABIF — Modification de la vérification téléphonique WhatsApp

## Parcours livré dans cette archive

1. Lorsqu’un étudiant termine son inscription, OCABIF crée automatiquement un code à six chiffres.
2. La demande et les informations de l’étudiant (nom, e-mail, faculté, téléphone) apparaissent dans **Gestion → Téléphones**.
3. Un membre de l’équipe ouvre le lien WhatsApp prérempli et transmet manuellement le code à l’étudiant.
4. L’étudiant saisit le code sur la page de vérification. Le serveur valide le code et marque le téléphone comme vérifié.
5. La validation de la carte d’étudiant reste une étape distincte et inchangée.

Aucun SMS, fournisseur SMS ou WhatsApp Business API n’est utilisé. Le lien `wa.me` ouvre WhatsApp ; l’envoi du message reste une action humaine.

## Fichiers modifiés

- `comptes/models.py` : conservation de l’empreinte HMAC pour la vérification et ajout d’un code chiffré temporaire, lisible uniquement depuis la vue réservée à l’équipe.
- `comptes/views.py` : génération automatique à l’inscription, vérification par l’étudiant et liste des codes dans l’espace équipe avec lien WhatsApp.
- `comptes/forms.py` : libellé du champ de code adapté à WhatsApp.
- `templates/comptes/verification.html` : interface étudiant mise à jour.
- `templates/comptes/gestion/telephones.html` : tableau équipe mis à jour.
- `comptes/tests.py` : tests ajoutés pour la génération, le chiffrement, la confidentialité et le lien WhatsApp.
- `requirements.txt` : ajout de `cryptography` pour le chiffrement temporaire.
- `comptes/migrations/0005_codeverification_code_chiffre.py` : migration de base de données.

## Sécurité

- Le code est généré côté serveur avec un générateur cryptographiquement sûr.
- Le code n’est jamais affiché à l’étudiant avant transmission manuelle.
- La base conserve l’empreinte HMAC pour comparer le code saisi et un code chiffré temporaire destiné à l’espace staff.
- Le code chiffré est effacé après validation, invalidation ou remplacement. Les codes expirés ne sont plus affichables.
- Les limites existantes restent actives : expiration après 10 minutes, maximum de 5 tentatives, délai de renvoi et plafond horaire.
- L’espace de transmission reste protégé par `staff_member_required`.
- Les anciens modèles et routes de vérification par message sont conservés pour compatibilité avec les demandes déjà ouvertes.

## Mise à jour de l’environnement

La dépendance `cryptography` est ajoutée à `requirements.txt`. Au déploiement, installer les dépendances puis appliquer les migrations Django :

```bash
pip install -r requirements.txt
python manage.py migrate
python manage.py check
python manage.py test comptes
```

Aucune nouvelle variable d’environnement n’est nécessaire : la clé de chiffrement temporaire est dérivée de `SECRET_KEY`. Il faut conserver une `SECRET_KEY` stable pendant la durée de validité des codes actifs.

## Vérifications réalisées pendant la préparation

- Compilation syntaxique des modules Python avec `compileall` : réussie.
- Test isolé du chiffrement/déchiffrement Fernet : réussi.
- Les tests Django n’ont pas pu être exécutés dans l’environnement de préparation, car Django n’y était pas installé et l’accès réseau nécessaire à son installation était indisponible. Ils restent à exécuter dans l’environnement du projet avant déploiement.

## Compatibilité / périmètre

Cette archive est une copie modifiée du projet fourni. Elle ne pousse aucun commit sur GitHub, ne modifie aucune base Supabase et ne déclenche aucun déploiement Render. Le reste des fonctionnalités du projet n’a pas été volontairement remanié.
