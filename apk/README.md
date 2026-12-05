# Application Android Ocabif

APK WebView qui ouvre l'application Ocabif déployée (`https://ocabif.onrender.com/`) en
plein écran, dans l'esprit du manifeste PWA : mode standalone, portrait, thème
`#1b1f4a`, icônes du site.

Fonctions prises en charge :

- navigation avec bouton retour Android ;
- liens externes (WhatsApp, `tel:`, autres sites) ouverts dans l'application adaptée ;
- téléversement de photos depuis les formulaires de l'application ;
- page « Vous êtes hors ligne » intégrée si le serveur est inaccessible.

## Construire l'APK

Prérequis : JDK 17 et SDK Android avec `build-tools;34.0.0` et `platforms;android-34`.

```bash
JAVA_HOME=… ANDROID_HOME=… bash build-apk.sh
```

Sortie : `build/Ocabif-1.0.0.apk`, signé avec `build/ocabif.keystore`
(généré automatiquement au premier build ; conservez-le pour publier des mises à jour
avec la même signature — pensez à définir votre propre mot de passe de keystore pour
un usage en production).

La version est définie dans `AndroidManifest.xml` (`versionCode`, `versionName`) et
dans `build-apk.sh` (`CODE`, `NOM`).

## Structure

- `AndroidManifest.xml` — application `fr.ocabif.app`, permission Internet uniquement ;
- `src/fr/ocabif/app/MainActivity.java` — activité WebView ;
- `res/` — thème, couleurs, écran de lancement, icônes (copiées depuis `static/icons/`) ;
- `assets/hors_ligne.html` — page hors-ligne ;
- `build-apk.sh` — build sans Gradle (aapt2, javac, d8, zipalign, apksigner).
