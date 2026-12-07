"""Helpers lieux : normalisation, clé de déduplication, création « sans doublons ».

Les doublons sont jugés sur une clé insensible à la casse, aux accents et aux espaces :
« bamako  », « Bamako » et « BàMako » sont la même ville.
"""
import unicodedata


def capitaliser(valeur):
    """« bamako » → « Bamako » (première lettre seulement, le reste inchangé)."""
    return normaliser_nom(valeur, 80)


def normaliser_nom(texte, maximum=80):
    """«  bamako  » → « Bamako » (espaces réduits, majuscule en tête, le reste inchangé)."""
    texte = " ".join((texte or "").split())[:maximum]
    return texte[:1].upper() + texte[1:] if texte else texte


def cle_nom(texte):
    """Clé de comparaison : sans accents, minuscule, espaces réduits."""
    decompose = unicodedata.normalize("NFKD", " ".join((texte or "").split()))
    sans_accents = "".join(c for c in decompose if not unicodedata.combining(c))
    return sans_accents.lower()


def trouver(queryset, nom, **criteres):
    """Cherche par clé insensible (majuscules, accents, espaces) sans rien créer."""
    cle = cle_nom(nom)
    for objet in queryset.filter(**criteres):
        if cle_nom(objet.nom) == cle:
            return objet
    return None


def trouver_ou_creer(queryset, nom, **criteres):
    """Cherche par clé insensible (majuscules, accents, espaces) puis crée si absent.

    Renvoie (objet, cree). Les nouveaux objets (villes, quartiers, filières) ne sont
    pas validés : invisibles aux autres jusqu'à validation par l'équipe.
    """
    objet = trouver(queryset, nom, **criteres)
    if objet is not None:
        return objet, False
    return queryset.model.objects.get_or_create(
        nom=normaliser_nom(nom, queryset.model._meta.get_field("nom").max_length), **criteres
    )[0], True
