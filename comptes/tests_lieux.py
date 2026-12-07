from django.test import TestCase
from django.urls import reverse

from comptes.lieux import cle_nom, trouver_ou_creer
from comptes.models import Filiere, Pays, Profil, Quartier, Ville
from comptes.testutils import bamako, creer_annonce, creer_membre, donnees_lieu, donnees_inscription

from annonces.forms import AnnonceForm
from annonces.models import Annonce, Categorie

from demandes.forms import DemandeForm


class DedoublonnageTests(TestCase):
    """Les doublons sont jugés sans tenir compte des majuscules, accents et espaces."""

    def test_cle_nom_insensible_aux_accents_majuscules_et_espaces(self):
        self.assertEqual(cle_nom("  Bamako  "), cle_nom("bamako"))
        self.assertEqual(cle_nom("Korofina"), cle_nom("kôrôfina"))
        self.assertNotEqual(cle_nom("Sotuba"), cle_nom("Sotuba Nord"))

    def test_trouver_ou_creer_reconnait_le_meme_nom(self):
        ville, _ = bamako()
        existant, cree = trouver_ou_creer(Quartier.objects, "  sogoniko ", ville=ville)
        self.assertFalse(cree)
        self.assertEqual(existant.nom, "Sogoniko")
        self.assertEqual(Quartier.objects.filter(ville=ville).filter(nom__iexact="sogoniko").count(), 1)

    def test_inscription_ville_avec_majuscules_et_accents_ne_cree_pas_de_doublon(self):
        self.client.post(reverse("comptes:inscription"), donnees_inscription(
            ville="autre", ville_autre="BÀMAKO  ", quartier="",
        ))
        self.assertFalse(Ville.objects.filter(nom__iexact="bamako").exclude(nom="Bamako").exists())

    def test_inscription_filiere_majuscules_ne_cree_pas_de_doublon(self):
        self.client.post(reverse("comptes:inscription"), donnees_inscription(
            email="aminata@example.com", telephone="76 10 20 30",
            filiere="autre", filiere_autre="ASTRONOMIE",
        ))
        self.client.logout()
        self.client.post(reverse("comptes:inscription"), donnees_inscription(
            email="moussa@example.com", telephone="76 20 30 40",
            filiere="autre", filiere_autre="Astronomie",
        ))
        self.assertEqual(Filiere.objects.filter(nom__iexact="astronomie").count(), 1)
        premiere = Profil.objects.get(utilisateur__email="aminata@example.com").filiere
        seconde = Profil.objects.get(utilisateur__email="moussa@example.com").filiere
        self.assertEqual(premiere, seconde)

    def test_mot_de_passe_invalide_ne_cree_aucune_ville(self):
        r = self.client.post(reverse("comptes:inscription"), donnees_inscription(
            ville="autre", ville_autre="Kati", quartier="",
            password1="court", password2="court",
        ))
        self.assertEqual(r.status_code, 200)
        self.assertFalse(Ville.objects.filter(nom__iexact="kati").exists())


class FormulairesLieuTests(TestCase):
    def setUp(self):
        self.membre = creer_membre()
        self.ville, self.quartier = bamako()
        self.categorie = Categorie.objects.first() or Categorie.objects.create(nom="Livres", slug="livres")

    def donnees_annonce(self, **extra):
        base = {"titre": "Table d'étude en bois", "categorie": str(self.categorie.pk),
                "description": "Solidâre, à venir chercher au quartier.",
                "prix": 12000, "etat": "bon", **donnees_lieu()}
        base.update(extra)
        return base

    def test_annonce_preremplie_depuis_le_profil(self):
        form = AnnonceForm(profil=self.membre.profil)
        self.assertEqual(form.initial["ville"], str(self.ville.pk))
        self.assertEqual(form.initial["quartier"], str(self.quartier.pk))
        self.assertEqual(form.initial["pays"], "ML")

    def test_annonce_enregistree_avec_pays_ville_quartier(self):
        form = AnnonceForm(self.donnees_annonce(), profil=self.membre.profil)
        self.assertTrue(form.is_valid(), form.errors)
        annonce = form.save(commit=False)
        annonce.vendeur = self.membre
        annonce.statut = Annonce.BROUILLON
        annonce.save()
        self.assertEqual(annonce.ville, self.ville)
        self.assertEqual(annonce.quartier, self.quartier)
        self.assertEqual(annonce.pays.code, "ML")

    def test_ville_hors_pays_refusee(self):
        senegal = Pays.objects.get_or_create(code="SN", defaults={"nom": "Sénégal"})[0]
        ville_senegal = Ville.objects.get_or_create(pays=senegal, nom="Dakar", defaults={"validee": True})[0]
        form = AnnonceForm(self.donnees_annonce(ville=str(ville_senegal.pk), quartier=""), profil=self.membre.profil)
        self.assertFalse(form.is_valid())
        self.assertIn("ville", form.errors)
        self.assertIn("n'appartient pas au pays", form.errors["ville"][0])

    def test_quartier_hors_ville_refuse(self):
        sikasso = Ville.objects.get_or_create(pays=self.ville.pays, nom="Sikasso", defaults={"validee": True})[0]
        quartier_ailleurs = Quartier.objects.create(ville=sikasso, nom="Wayerma", validee=True)
        form = AnnonceForm(self.donnees_annonce(quartier=str(quartier_ailleurs.pk)), profil=self.membre.profil)
        self.assertFalse(form.is_valid())
        self.assertIn("quartier", form.errors)
        self.assertIn("n'appartient pas à la ville", form.errors["quartier"][0])

    def test_quartier_requis_si_la_ville_en_a(self):
        form = AnnonceForm(self.donnees_annonce(quartier=""), profil=self.membre.profil)
        self.assertFalse(form.is_valid())
        self.assertIn("quartier", form.errors)

    def test_quartier_facultatif_si_la_ville_n_en_a_pas(self):
        koutiala = Ville.objects.get_or_create(pays=self.ville.pays, nom="Koutiala", defaults={"validee": True})[0]
        form = AnnonceForm(self.donnees_annonce(ville=str(koutiala.pk), quartier=""), profil=self.membre.profil)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertIsNone(form.cleaned_data["quartier_obj"])

    def test_ville_autre_cree_une_ville_non_validee_pour_le_membre(self):
        form = AnnonceForm(
            self.donnees_annonce(ville="autre", ville_autre=" ouélessébougou ", quartier=""),
            profil=self.membre.profil,
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertIsNone(form.cleaned_data["ville_obj"])  # clean() ne crée rien, il mémorise la saisie
        form.resoudre_lieux()  # appelé par save(), une fois le formulaire entièrement valide
        ville = Ville.objects.get(nom="Ouélessébougou")
        self.assertFalse(ville.validee)
        self.assertEqual(form.cleaned_data["ville_obj"], ville)

    def test_je_cherche_quartier_jamais_obligatoire(self):
        form = DemandeForm(
            {"titre": "Cherche table d'étude", "categorie": str(self.categorie.pk), "description": "Pour réviser tranquille, merci.",
             "budget_max": 10000, "pays": "ML", "ville": str(self.ville.pk), "quartier": ""},
            profil=self.membre.profil,
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertIsNone(form.cleaned_data["quartier_obj"])


class SlugEtRedirectionTests(TestCase):
    def test_changement_de_ville_ne_casse_pas_l_url(self):
        vendeur = creer_membre()
        annonce = creer_annonce(vendeur)
        ancienne_url = annonce.get_absolute_url()
        sikasso = Ville.objects.get_or_create(pays=annonce.ville.pays, nom="Sikasso", defaults={"validee": True})[0]
        annonce.ville = sikasso
        annonce.quartier = None
        annonce.save()
        nouvelle_url = annonce.get_absolute_url()
        self.assertIn("sikasso", nouvelle_url)
        r = self.client.get(ancienne_url)
        self.assertEqual(r.status_code, 301)
        self.assertEqual(r["Location"], nouvelle_url)


class GestionListesTests(TestCase):
    def test_page_et_validation_d_une_ville_proposee_par_un_membre(self):
        equipe = creer_membre(staff=True)
        ville, _ = bamako()
        en_attente = Ville.objects.create(pays=ville.pays, nom="Kati", validee=False)
        self.client.force_login(equipe)
        r = self.client.get(reverse("comptes:gestion_listes"))
        self.assertContains(r, "Kati")
        self.client.post(reverse("comptes:valider_lieu", args=["ville", en_attente.pk]))
        en_attente.refresh_from_db()
        self.assertTrue(en_attente.validee)

    def test_acces_reserve_a_l_equipe(self):
        membre = creer_membre()
        self.client.force_login(membre)
        r = self.client.get(reverse("comptes:gestion_listes"))
        self.assertEqual(r.status_code, 302)

    def test_filiere_proposee_puis_validee_devient_choisisable(self):
        equipe = creer_membre(staff=True)
        filiere = Filiere.objects.create(nom="Droit — Université de Ségou", validee=False)
        self.client.force_login(equipe)
        self.client.post(reverse("comptes:valider_lieu", args=["filiere", filiere.pk]))
        form = donnees_inscription(email="neuf@example.com", telephone="76 99 88 77")
        form["filiere"] = str(filiere.pk)
        self.client.logout()
        r = self.client.post(reverse("comptes:inscription"), form)
        self.assertRedirects(r, reverse("comptes:verification"))


class AffichageLieuTests(TestCase):
    def test_carte_affiche_quartier_et_ville(self):
        vendeur = creer_membre()
        annonce = creer_annonce(vendeur)
        self.assertEqual(annonce.lieu_affiche, "Badalabougou, Bamako")
        r = self.client.get("/annonces/")
        self.assertContains(r, "Badalabougou, Bamako")
