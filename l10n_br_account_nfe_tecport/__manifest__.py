# Copyright 2026 TECPORT
# License AGPL-3 - See http://www.gnu.org/licenses/agpl-3.0.html
{
    "name": "Brazilian Localization Account NF-e (TECPORT)",
    "summary": "Installments and payment method of the invoice in the NF-e",
    "license": "AGPL-3",
    "category": "Localisation",
    "author": "TECPORT",
    "website": "https://github.com/OCA/l10n-brazil",
    "version": "18.0.1.0.0",
    "depends": ["l10n_br_account", "l10n_br_nfe"],
    "data": ["views/account_move_view.xml"],
    "installable": True,
    "auto_install": True,
}
