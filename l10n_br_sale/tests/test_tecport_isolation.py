# Copyright 2026 TECPORT
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).
from odoo.tests.common import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged("post_install", "-at_install", "tecport_isolation")
class TestTecportSaleIsolation(AccountTestInvoicingCommon):
    @classmethod
    def setup_company_data(cls, company_name, chart_template=None, **kwargs):
        peru = cls.env.ref("base.pe")
        return super().setup_company_data(
            company_name,
            chart_template,
            country_id=peru.id,
            account_fiscal_country_id=peru.id,
            currency_id=cls.env.ref("base.PEN").id,
            **kwargs,
        )

    def test_fisc_015_no_br_operation_on_foreign_order(self):
        """FISC-015/019: a Peruvian order never gets a BR fiscal operation,
        even when created with a Brazilian active company."""
        company_br = self.env["res.company"].create(
            {
                "name": "TECPORT Brasil (teste)",
                "country_id": self.env.ref("base.br").id,
                "account_fiscal_country_id": self.env.ref("base.br").id,
            }
        )
        self.env.user.company_ids |= company_br
        order = (
            self.env["sale.order"]
            .sudo()  # Enterprise (Avatax) reads fiscal positions on create
            .with_company(company_br)
            .create(
                {
                    "partner_id": self.partner_a.id,
                    "company_id": self.company_data["company"].id,
                }
            )
        )
        self.assertFalse(order.fiscal_operation_id)
