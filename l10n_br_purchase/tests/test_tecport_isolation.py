# Copyright 2026 TECPORT
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).
from lxml import etree

from odoo.tests.common import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.addons.l10n_br_account.tests.product_code import ProductCodeMixin


@tagged("post_install", "-at_install", "tecport_isolation")
class TestTecportPurchaseIsolation(ProductCodeMixin, AccountTestInvoicingCommon):
    country_code = "PE"

    def test_fisc_005_purchase_form_independent_of_active_company(self):
        """FISC-005/015: the Brazilian part of the purchase form does not
        depend on the active company, and a Peruvian purchase order created
        with a Brazilian active company gets no Brazilian fiscal operation."""
        company_pe = self.company_data["company"]
        company_br = self.env["res.company"].create(
            {
                "name": "TECPORT Brasil (teste compra)",
                "country_id": self.env.ref("base.br").id,
                "account_fiscal_country_id": self.env.ref("base.br").id,
            }
        )
        self.env.user.company_ids |= company_br
        br_fields = set(
            self.env["ir.model.fields"]
            .search(
                [
                    ("model", "in", ["purchase.order", "purchase.order.line"]),
                    ("modules", "ilike", "l10n_br"),
                ]
            )
            .mapped("name")
        )

        def br_nodes(company):
            arch = etree.fromstring(
                self.env["purchase.order"]
                .with_company(company)
                .get_view(view_type="form")["arch"]
            )
            return [
                (node.get("name"), node.get("invisible"), node.get("column_invisible"))
                for node in arch.iter("field")
                if node.get("name") in br_fields
            ]

        self.assertEqual(br_nodes(company_pe), br_nodes(company_br))

        order = (
            self.env["purchase.order"]
            .sudo()
            .with_company(company_br)
            .create({"partner_id": self.partner_a.id, "company_id": company_pe.id})
        )
        self.assertFalse(order.l10n_br_is_br)
        self.assertFalse(order.fiscal_operation_id)
