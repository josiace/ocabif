"""Réglages d'Ocabif — petites annonces entre étudiants vérifiés."""
import os
import sys
from pathlib import Path

import dj_database_url

BASE_DIR = Path(__file__).resolve().parent.parent


def env_bool(name, default=False):
    return os.environ.get(name, str(default)).lower() in ("1", "true", "yes", "on")


TESTING = "test" in sys.argv[1:2]
DEBUG = env_bool("DEBUG", TESTING)
SECRET_KEY = os.environ.get("SECRET_KEY", "dev-seulement-changez-moi")
if not DEBUG and SECRET_KEY == "dev-seulement-changez-moi":
    raise RuntimeError("Définissez SECRET_KEY en production.")

ALLOWED_HOSTS = [h for h in os.environ.get("ALLOWED_HOSTS", "localhost,127.0.0.1,testserver").split(",") if h]
CSRF_TRUSTED_ORIGINS = [o for o in os.environ.get("CSRF_TRUSTED_ORIGINS", "").split(",") if o]

RENDER_HOST = os.environ.get("RENDER_EXTERNAL_HOSTNAME", "")
if RENDER_HOST:
    ALLOWED_HOSTS.append(RENDER_HOST)
    CSRF_TRUSTED_ORIGINS.append(f"https://{RENDER_HOST}")

SITE_NAME = "Ocabif"
SITE_URL = os.environ.get(
    "SITE_URL", f"https://{RENDER_HOST}" if RENDER_HOST else "http://localhost:8000"
).rstrip("/")
SITE_TAGLINE = "Achetez et vendez neufs et d'occasion, près de chez vous"
CONTACT_EMAIL = os.environ.get("CONTACT_EMAIL", "afletounoudouprince5@gmail.com")
CONTACT_TELEPHONE = os.environ.get("CONTACT_TELEPHONE", "+223 69 54 93 91")
# Code du site dans la Google Search Console (balise meta "google-site-verification"), vide par défaut.
GOOGLE_SITE_VERIFICATION = os.environ.get("GOOGLE_SITE_VERIFICATION", "")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.sitemaps",
    "django.contrib.humanize",
    "comptes",
    "annonces",
    "messagerie",
    "avis",
    "pub",
    "pwa",
    "demandes",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "config.middleware.NoIndexMiddleware",
    "config.middleware.HorsLigneMiddleware",
    "config.middleware.MesureMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "config.context_processors.site",
                "config.context_processors.devise",
                "messagerie.context_processors.non_lus",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": dj_database_url.config(
        default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}", conn_max_age=600, conn_health_checks=True
    )
}

AUTHENTICATION_BACKENDS = ["comptes.backends.ConnexionLimitee"]
CONNEXION_MAX_ECHECS = 10
CONNEXION_BLOCAGE_S = 15 * 60
if os.environ.get("DATABASE_URL"):
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.db.DatabaseCache", "LOCATION": "cache_ocabif"}}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "fr"
TIME_ZONE = "Africa/Bamako"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

S3_ENDPOINT = os.environ.get("AWS_ENDPOINT_URL_S3", "")
if S3_ENDPOINT and not TESTING:
    from botocore.config import Config

    _s3 = {
        "endpoint_url": S3_ENDPOINT,
        "region_name": os.environ.get("AWS_REGION", "eu-central-1"),
        "access_key": os.environ["AWS_ACCESS_KEY_ID"],
        "secret_key": os.environ["AWS_SECRET_ACCESS_KEY"],
        "file_overwrite": False,
        "default_acl": None,
        "client_config": Config(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
        ),
    }
    STORAGES["default"] = {
        "BACKEND": "storages.backends.s3.S3Storage",
        "OPTIONS": {
            **_s3,
            "bucket_name": os.environ.get("S3_BUCKET_ANNONCES", "annonces"),
            "querystring_auth": False,
            "object_parameters": {"CacheControl": "public, max-age=604800"},
        },
    }
    STORAGES["prive"] = {
        "BACKEND": "storages.backends.s3.S3Storage",
        "OPTIONS": {**_s3, "bucket_name": os.environ.get("S3_BUCKET_CARTES", "cartes-etudiants")},
    }

MEDIA_URL = "media/"
MEDIA_ROOT = Path(os.environ.get("MEDIA_ROOT", BASE_DIR / "media"))
# Cartes d'étudiant : dossier PRIVÉ, jamais servi par une URL publique.
PRIVATE_ROOT = Path(os.environ.get("PRIVATE_ROOT", BASE_DIR / "private"))

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_URL = "comptes:connexion"
LOGIN_REDIRECT_URL = "annonces:accueil"
LOGOUT_REDIRECT_URL = "annonces:accueil"

# Limites métier (voir la spécification)
MAX_PHOTOS_PAR_ANNONCE = 5
PHOTO_MAX_COTE = 1200
FENETRE_AVIS_JOURS = 30
DELAI_REVELATION_AVIS_JOURS = 7
SEUIL_ALERTE_MOYENNE = 3.0
SEUIL_ALERTE_NB_AVIS = 5
SEUIL_ALERTE_SIGNALEMENTS = 3
ANNONCES_PAR_PAGE = 12
# « Je cherche » : durée de vie d'une recherche et nombre maximum de recherches en cours par membre.
DEMANDE_DUREE_JOURS = 60
DEMANDES_ACTIVES_MAX = 5
MAX_UPLOAD_OCTETS = 8 * 1024 * 1024
CODE_TEL_VALIDITE_MIN = 1440  # 24 h (code de secours envoyé par l'équipe)
CODE_TEL_MAX_TENTATIVES = 5
CODE_TEL_DELAI_RENVOI_S = 60
CODE_TEL_MAX_PAR_HEURE = 5
# Vérification du téléphone par message entrant (WhatsApp / SMS) confirmée par l'équipe : la demande reste valable 72 h.
VERIF_MESSAGE_VALIDITE_H = 72
VERIF_MESSAGE_MAX_PAR_JOUR = 5
MESSAGES_MAX_PAR_MINUTE = 20
# Vérification provisoire : pendant VERIF_PROVISOIRE_H après l'inscription, un membre au
# téléphone non confirmé, non refusé et non suspendu peut publier et répondre aux
# conversations, mais pas en démarrer ni noter. Passé ce délai, ses contenus sont masqués.
VERIF_PROVISOIRE_H = 48
# Annonces actives (en ligne) maximum sans pièce vérifiée. Réglage modifiable par variable d'environnement.
ANNONCES_SANS_CARTE_MAX = int(os.environ.get("ANNONCES_SANS_CARTE_MAX", "5"))

# Fournisseur de SMS : par défaut affiche le code dans la console (développement).
# Pour la production, écrire une fonction f(numero, message) et la référencer ici.
SMS_BACKEND = os.environ.get("SMS_BACKEND", "comptes.sms.backend_console")

# Pages privées : jamais indexées par les moteurs de recherche (en-tête X-Robots-Tag).
NOINDEX_PREFIXES = (
    "/sw.js", "/manifest.webmanifest", "/hors-ligne/", "/demarrage/",
    "/admin/", "/gestion/", "/compte/", "/messages/", "/avis/", "/pub/",
    "/connexion/", "/inscription/", "/deconnexion/", "/mot-de-passe/",
    "/signaler/", "/membres/", "/mes-annonces/", "/annonces/nouvelle/", "/mes-demandes/",
)
SERVE_MEDIA = env_bool("SERVE_MEDIA", DEBUG)
# Change la version du cache hors ligne si besoin de forcer une mise à jour chez tous les utilisateurs.
PWA_VERSION = os.environ.get("PWA_VERSION", "1")

# Mesure d'audience et conversions vers Growth Copilot. Sans GROWTH_URL et GROWTH_KEY,
# rien n'est envoyé et rien ne casse : la clé ne vit jamais dans le code.
GROWTH_URL = os.environ.get("GROWTH_URL", "").rstrip("/")
GROWTH_KEY = os.environ.get("GROWTH_KEY", "")
GROWTH_DELAI_S = 70  # délai d'attente HTTP de l'envoi (jamais bloquant : envoi en arrière-plan)
COOKIE_UTM = "ocutm"  # cookie interne d'attribution (30 jours), sans donnée personnelle
COOKIE_VISITE = "ocv"  # cookie de date : une visite par navigateur et par jour
COOKIE_UTM_JOURS = 30
VISITES_SOURCES_MAX = 200  # nombre de sources distinctes par jour (garde-fou anti-abus)
VISITE_SOURCE_MAX = 60     # longueur maximale d'une source nettoyée

# E-mails : console en développement, SMTP si EMAIL_HOST est défini.
if os.environ.get("EMAIL_HOST"):
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    EMAIL_HOST = os.environ["EMAIL_HOST"]
    EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
    EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
    EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
    EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", True)
else:
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "Ocabif <no-reply@ocabif.example>")

if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", True)
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 31536000
    SECURE_CONTENT_TYPE_NOSNIFF = True

# Tests : hachage rapide (jamais utilisé en production).
if TESTING:
    PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
