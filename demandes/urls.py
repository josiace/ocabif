from django.urls import path, re_path

from . import views

app_name = "demandes"

urlpatterns = [
    path("je-cherche/", views.liste, name="liste"),
    path("je-cherche/<int:pk>/proposer/", views.proposer, name="proposer"),
    path("je-cherche/<int:pk>/apercu.jpg", views.apercu, name="apercu"),
    re_path(r"^je-cherche/(?P<slug>[-\w]+)-(?P<pk>\d+)/$", views.detail, name="detail"),
    # Espace personnel (noindex)
    path("mes-demandes/", views.mes_demandes, name="mes_demandes"),
    path("mes-demandes/nouvelle/", views.creer, name="creer"),
    path("mes-demandes/<int:pk>/modifier/", views.modifier, name="modifier"),
    path("mes-demandes/<int:pk>/publiee/", views.publiee, name="publiee"),
    path("mes-demandes/<int:pk>/trouvee/", views.trouvee, name="trouvee"),
    path("mes-demandes/<int:pk>/relancer/", views.relancer, name="relancer"),
    path("mes-demandes/<int:pk>/supprimer/", views.supprimer, name="supprimer"),
]
