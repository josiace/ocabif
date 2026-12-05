"""Devise de référence de chaque pays semé (affichage indicatif, FCFA reste la devise du site)."""
from django.db import migrations

DEVISES_PAR_CODE = {
    "ML": "XOF", "BF": "XOF", "BJ": "XOF", "CI": "XOF", "NE": "XOF", "SN": "XOF", "TG": "XOF",
    "CM": "XAF", "TD": "XAF", "CF": "XAF", "GA": "XAF", "CG": "XAF",
    "GN": "GNF", "MR": "MRU", "NG": "NGN", "GH": "GHS",
    "KE": "KES", "TZ": "TZS", "UG": "UGX", "RW": "RWF", "ET": "ETB",
    "ZA": "ZAR", "ZM": "ZMW", "ZW": "USD", "MW": "MWK", "MZ": "MZN", "AO": "AOA",
    "MG": "MGA", "MU": "MUR",
    "MA": "MAD", "DZ": "DZD", "TN": "TND", "EG": "EGP", "LY": "LYD", "SD": "SDG",
    "FR": "EUR", "BE": "EUR", "LU": "EUR", "IE": "EUR", "DE": "EUR", "ES": "EUR",
    "IT": "EUR", "PT": "EUR", "NL": "EUR", "AT": "EUR", "GR": "EUR",
    "CH": "CHF", "CA": "CAD", "US": "USD", "GB": "GBP",
    "SE": "SEK", "NO": "NOK", "DK": "DKK", "FI": "EUR", "PL": "PLN",
    "RO": "RON", "UA": "UAH", "RU": "RUB", "TR": "TRY",
    "CN": "CNY", "IN": "INR", "PK": "PKR", "BD": "BDT", "ID": "IDR", "MY": "MYR",
    "SG": "SGD", "JP": "JPY", "KR": "KRW", "VN": "VND", "PH": "PHP",
    "SA": "SAR", "AE": "AED", "QA": "QAR", "KW": "KWD",
    "BR": "BRL", "AR": "ARS", "MX": "MXN", "CO": "COP",
    "AU": "AUD", "NZ": "NZD",
}


def attribuer(apps, edition):
    Pays = apps.get_model("comptes", "Pays")
    for code, devise in DEVISES_PAR_CODE.items():
        Pays.objects.filter(code=code).update(devise=devise)


class Migration(migrations.Migration):

    dependencies = [
        ("comptes", "0011_devise_pays"),
    ]

    operations = [
        migrations.RunPython(attribuer, migrations.RunPython.noop),
    ]
