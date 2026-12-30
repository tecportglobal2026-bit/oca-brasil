# Copyright (C) 2009 - TODAY Renato Lima - Akretion
# License AGPL-3 - See http://www.gnu.org/licenses/agpl-3.0.html

from odoo import Command, api, fields, models


class FiscalTax(models.Model):
    _inherit = "l10n_br_fiscal.tax"

    def account_taxes(
        self, user_type="sale", fiscal_operation=False, company=False, cfop=False
    ):
        account_taxes = self.env["account.tax"]
        # `deductible_taxes` is company dependent, so reading it off the record
        # as it comes answers for whatever company sits in the environment, not
        # for the one the caller asked about. Every caller passes the company of
        # its own document, and the answer has to follow that company: otherwise
        # the same purchase line takes the deductible taxes or not depending on
        # which company the user happens to have selected.
        if fiscal_operation and company:
            fiscal_operation = fiscal_operation.with_company(company)
        for fiscal_tax in self:
            if self._is_informative_tax_domain(fiscal_tax.tax_domain):
                # TECPORT: informative IBS/CBS stay in the fiscal document and
                # never get a journal item
                continue
            taxes = fiscal_tax._account_taxes(company)
            # TECPORT: an import entry takes the import taxes of the group, when
            # it has any; every other operation never takes them.
            import_taxes = taxes.filtered(
                lambda t: t.l10n_br_import_only and t.type_tax_use == user_type
            )
            is_import = bool(cfop) and cfop.code[:1] == "3"
            taxes = import_taxes if is_import and import_taxes else taxes - import_taxes
            # Atualiza os impostos contábeis relacionados aos impostos fiscais
            account_taxes |= taxes.filtered(
                lambda t: t.type_tax_use == user_type and t.active and not t.deductible
            )
            # Caso a operação fiscal esteja definida para usar o impostos
            # dedutíveis os impostos contáveis dedutíveis são adicionados na linha
            # da movimentação/fatura
            if fiscal_operation and fiscal_operation.deductible_taxes:
                account_taxes |= taxes.filtered(
                    lambda t: t.type_tax_use == user_type and t.active and t.deductible
                )

        return account_taxes

    def _account_taxes(self, company=False):
        self.ensure_one()
        if not company:
            company = self.env.company
            if self.env.context.get("default_company_id") or self.env.context.get(
                "allowed_company_ids"
            ):
                company = self.env["res.company"].browse(
                    self.env.context.get("default_company_id")
                    or self.env.context.get("allowed_company_ids")[0]
                )
        # TECPORT: a branch (Odoo 17+) uses the tax groups and taxes of its
        # parent company, so search with the native company domain
        # ("parent_of") instead of the exact company. Otherwise every invoice
        # of a branch (e.g. TECPORT BRASIL SC, branch of LTDA) gets no
        # accounting tax at all and its journal entry has no tax lines.
        TaxGroup = self.env["account.tax.group"]
        Tax = self.env["account.tax"]
        account_tax_groups = TaxGroup.search(
            [("fiscal_tax_group_id", "=", self.tax_group_id.id)]
            + TaxGroup._check_company_domain(company),
            limit=1,  # one accounting group per fiscal group (OCA rule)
        )
        return Tax.search(
            [
                ("tax_group_id", "=", account_tax_groups.id),
                ("active", "=", True),
            ]
            + Tax._check_company_domain(company)
        )

    def _create_account_tax(self):
        for fiscal_tax in self:
            account_taxes = fiscal_tax._account_taxes()
            if not account_taxes:
                tax_users = {"sale": "out", "purchase": "in"}

                for tax_use in tax_users.keys():
                    tax_values = {
                        "name": fiscal_tax.name + " " + tax_users.get(tax_use),
                        "type_tax_use": tax_use,
                        "fiscal_tax_ids": [Command.link(fiscal_tax.id)],
                        "tax_group_id": fiscal_tax.tax_group_id.account_tax_group().id,
                        "amount": 0.00,
                    }

                    self.env["account.tax"].create(tax_values)

            else:
                account_taxes.write({"fiscal_tax_ids": [Command.link(fiscal_tax.id)]})

    @api.model_create_multi
    def create(self, vals_list):
        fiscal_taxes = super().create(vals_list)
        fiscal_taxes._create_account_tax()
        return fiscal_taxes

    def unlink(self):
        for fiscal_tax in self:
            account_taxes = fiscal_tax._account_taxes()
            for account_tax in account_taxes:
                account_tax.fiscal_tax_ids -= fiscal_tax

                if not account_tax.fiscal_tax_ids:
                    active_datetime = fields.Datetime.to_string(fields.Datetime.now())

                    account_tax.write(
                        {
                            "name": (account_tax.name + " Inative " + active_datetime),
                            "fiscal_tax_ids": False,
                            "active": False,
                        }
                    )
        return super().unlink()
