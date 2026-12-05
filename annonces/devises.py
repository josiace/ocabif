"""Devises d'affichage : taux statiques approximatifs, sans service externe.

Le FCFA (XOF) est la devise de référence du site : les prix sont stockés, filtrés
et indexés en XOF. Les autres devises ne servent qu'à l'affichage, de façon
indicative (préfixe « ≈ »). Les taux ci-dessous sont des ordres de grandeur
à entretenir à la main ; le XOF/EUR, lui, est une parité fixe exacte.
"""

MAJ_LE = "2026-02"

# 1 XOF ≈ TAUX[devise] (inverse du taux usuel « 1 devise = n XOF »).
TAUX = {
    "XOF": 1.0,
    "EUR": 1 / 655.957,
    "USD": 0.00167,
    "GBP": 0.00127,
    "CAD": 0.00227,
    "CHF": 0.00186,
    "MAD": 0.0166,
    "DZD": 0.222,
    "TND": 0.0051,
    "LYD": 0.0032,
    "EGP": 0.08,
    "SDG": 1.0,
    "NGN": 2.5,
    "GHS": 0.0258,
    "GNF": 14.3,
    "MRU": 0.0667,
    "CDF": 4.76,
    "KES": 0.215,
    "TZS": 4.4,
    "UGX": 6.2,
    "RWF": 2.3,
    "ETB": 0.216,
    "ZAR": 0.0307,
    "ZMW": 0.045,
    "MWK": 2.89,
    "MZN": 0.106,
    "AOA": 1.52,
    "MGA": 7.7,
    "MUR": 0.077,
    "SAR": 0.00625,
    "AED": 0.00634,
    "QAR": 0.00642,
    "KWD": 0.000517,
    "TRY": 0.063,
    "RUB": 0.153,
    "UAH": 0.0683,
    "RON": 0.00766,
    "CNY": 0.0121,
    "INR": 0.143,
    "PKR": 0.467,
    "BDT": 0.203,
    "IDR": 27.2,
    "MYR": 0.0074,
    "SGD": 0.00225,
    "JPY": 0.258,
    "KRW": 2.4,
    "VND": 42.3,
    "PHP": 0.0967,
    "BRL": 0.00966,
    "ARS": 1.75,
    "MXN": 0.034,
    "COP": 6.83,
    "AUD": 0.00263,
    "NZD": 0.00288,
}

SYMBOLES = {
    "XOF": "FCFA", "EUR": "€", "USD": "$", "GBP": "£", "CAD": "CA$", "CHF": "CHF",
    "MAD": "DH", "DZD": "DA", "TND": "DT", "LYD": "LD", "EGP": "E£", "SDG": "SDG",
    "NGN": "₦", "GHS": "GH₵", "GNF": "FG", "MRU": "UM", "CDF": "FC", "KES": "KSh",
    "TZS": "TSh", "UGX": "USh", "RWF": "FRw", "ETB": "Br", "ZAR": "R", "ZMW": "ZK",
    "MWK": "MK", "MZN": "MT", "AOA": "Kz", "MGA": "Ar", "MUR": "₨", "SAR": "SR",
    "AED": "AED", "QAR": "QR", "KWD": "KD", "TRY": "₺", "RUB": "₽", "UAH": "₴",
    "RON": "lei", "CNY": "¥", "INR": "₹", "PKR": "₨", "BDT": "৳", "IDR": "Rp",
    "MYR": "RM", "SGD": "S$", "JPY": "¥", "KRW": "₩", "VND": "₫", "PHP": "₱",
    "BRL": "R$", "ARS": "AR$", "MXN": "MX$", "COP": "COL$", "AUD": "A$", "NZD": "NZ$",
}

# Libellés du sélecteur de devise (pied de page), FCFA en premier.
LIBELLES = {
    "XOF": "FCFA", "EUR": "Euro", "USD": "Dollar US", "GBP": "Livre sterling",
    "CAD": "Dollar canadien", "CHF": "Franc suisse", "MAD": "Dirham marocain",
    "DZD": "Dinar algérien", "TND": "Dinar tunisien", "LYD": "Dinar libyen",
    "EGP": "Livre égyptienne", "SDG": "Livre soudanaise", "NGN": "Naira",
    "GHS": "Cedi", "GNF": "Franc guinéen", "MRU": "Ouguiya", "CDF": "Franc congolais",
    "KES": "Shilling kényan", "TZS": "Shilling tanzanien", "UGX": "Shilling ougandais",
    "RWF": "Franc rwandais", "ETB": "Birr éthiopien", "ZAR": "Rand", "ZMW": "Kwacha",
    "MWK": "Kwacha malawite", "MZN": "Metical", "AOA": "Kwanza", "MGA": "Ariary",
    "MUR": "Roupie mauricienne", "SAR": "Riyal saoudien", "AED": "Dirham des Émirats",
    "QAR": "Riyal qatari", "KWD": "Dinar koweïtien", "TRY": "Livre turque",
    "RUB": "Rouble", "UAH": "Hryvnia", "RON": "Leu roumain", "CNY": "Yuan",
    "INR": "Roupie indienne", "PKR": "Roupie pakistanaise", "BDT": "Taka",
    "IDR": "Roupie indonésienne", "MYR": "Ringgit", "SGD": "Dollar de Singapour",
    "JPY": "Yen", "KRW": "Won", "VND": "Dong", "PHP": "Peso philippin",
    "BRL": "Réal", "ARS": "Peso argentin", "MXN": "Peso mexicain",
    "COP": "Peso colombien", "AUD": "Dollar australien", "NZD": "Dollar néo-zélandais",
}

# Les parités CFA (XAF) sont identiques au XOF : on affiche du FCFA sans conversion.
DEVISES_CFA = ("XOF", "XAF")


def convertir(prix_xof, devise):
    """Prix XOF (int) → montant entier arrondi dans la devise, ou None si inconnue."""
    if prix_xof in (None, ""):
        return None
    try:
        prix = int(prix_xof)
    except (TypeError, ValueError):
        return None
    taux = TAUX.get(devise)
    if not taux or devise in DEVISES_CFA:
        return None
    return max(1, round(prix * taux))
