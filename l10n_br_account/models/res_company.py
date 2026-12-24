# 2024 Copyright (C) Akretion (<http://www.akretion.com>)
# License AGPL-3 - See http://www.gnu.org/licenses/agpl-3.0.html

from odoo import fields, models
from odoo.exceptions import UserError


class ResCompany(models.Model):
    _inherit = "res.company"

    l10n_br_import_advance_account_id = fields.Many2one(
        comodel_name="account.account",
        string="Conta de adiantamentos de importação",
        domain="[('account_type', 'not in', "
        "('asset_receivable', 'liability_payable', 'off_balance'))]",
        help="TECPORT: when set, posting a vendor bill of an import (CFOP 3xxx) "
        "leaves in the supplier account only the goods; taxes, customs expenses "
        "and freight are written off against this account, where they were paid "
        "in advance. A branch without account uses the one of its parent.",
    )

    def _l10n_br_get_import_advance_account(self):
        self.ensure_one()
        for company in (self | self.parent_ids).sorted(
            lambda c: len(c.parent_ids), reverse=True
        ):
            if company.l10n_br_import_advance_account_id:
                return company.l10n_br_import_advance_account_id
        return self.env["account.account"]

    def write(self, values):
        """
        Overriden so we can change the currency_id of base.main_company
        and specific demo companies even if constraints would normally prevent it.
        """
        try:
            return super().write(values)
        except UserError as e:
            brl_currency = self.env.ref("base.BRL", raise_if_not_found=False)
            usd_currency = self.env.ref("base.USD", raise_if_not_found=False)
            if (
                not brl_currency
                or not usd_currency
                or values.get("currency_id") not in (brl_currency.id, usd_currency.id)
            ):
                raise e

            demo_refs = [
                "base.main_company",
                "l10n_br_base.empresa_simples_nacional",
                "l10n_br_base.empresa_lucro_presumido",
            ]

            allowed_companies = self.env["res.company"]
            for ref in demo_refs:
                company = self.env.ref(ref, raise_if_not_found=False)
                if company:
                    allowed_companies |= company

            if allowed_companies and not (self - allowed_companies):
                return models.Model.write(self, values)

            raise e
