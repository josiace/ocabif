from django.test import TestCase


class SanteTests(TestCase):
    """La page /sante/ doit répondre sans aucune requête SQL."""

    def test_get_sans_requete_sql(self):
        with self.assertNumQueries(0):
            response = self.client.get("/sante/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/plain")
        self.assertEqual(response.content, b"ok")
        self.assertEqual(response["Cache-Control"], "no-store")
        self.assertEqual(response["X-Robots-Tag"], "noindex")

    def test_head_sans_requete_sql(self):
        with self.assertNumQueries(0):
            response = self.client.head("/sante/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "no-store")
        self.assertEqual(response["X-Robots-Tag"], "noindex")
