"""Envoi de SMS. Le fournisseur est interchangeable via settings.SMS_BACKEND.

En développement, le code s'affiche dans la console du serveur. Pour la production,
écrivez une fonction `f(numero, message)` (Orange SMS API, Twilio, WhatsApp Business…)
et indiquez son chemin dans la variable d'environnement SMS_BACKEND.
"""
import logging

from django.conf import settings
from django.utils.module_loading import import_string

logger = logging.getLogger("ocabif.sms")


def backend_console(numero, message):
    logger.warning("SMS → %s : %s", numero, message)
    print(f"\n[SMS → {numero}] {message}\n", flush=True)


def envoyer_sms(numero, message):
    return import_string(settings.SMS_BACKEND)(numero, message)
