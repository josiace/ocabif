import re

from django.core.exceptions import ValidationError


def normaliser_telephone(valeur):
    """'70 12 34 56' → '+22370123456'. Accepte aussi +223… et 00223…"""
    brut = re.sub(r"[\s().\-]", "", valeur or "")
    if brut.startswith("00"):
        brut = "+" + brut[2:]
    if re.fullmatch(r"\d{8}", brut):
        brut = "+223" + brut
    elif re.fullmatch(r"223\d{8}", brut):
        brut = "+" + brut
    if not re.fullmatch(r"\+\d{8,15}", brut):
        raise ValidationError("Numéro invalide. Exemple : 70 12 34 56 ou +223 70 12 34 56.")
    return brut
