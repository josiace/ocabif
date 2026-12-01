def non_lus(request):
    utilisateur = getattr(request, "user", None)
    if utilisateur is None or not utilisateur.is_authenticated:
        return {"nb_non_lus": 0}
    from .models import Message

    return {"nb_non_lus": Message.objects.filter(destinataire=utilisateur, lu=False).count()}
