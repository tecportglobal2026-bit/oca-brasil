# Copyright 2026 TECPORT
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).
from odoo.tests.common import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.addons.l10n_br_account.tests.product_code import ProductCodeMixin


@tagged("post_install", "-at_install", "tecport_isolation")
class TestTecportSaleIsolation(ProductCodeMixin, AccountTestInvoicingCommon):
    country_code = "PE"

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

    def test_fisc_005_order_form_br_part_independent_of_active_company(self):
        """FISC-005: Brazilian fields of the order form do not depend on the
        active company, and are conditioned on the owning company."""
        from lxml import etree

        company_br = self.env["res.company"].create(
            {
                "name": "TECPORT Brasil (teste form)",
                "country_id": self.env.ref("base.br").id,
                "account_fiscal_country_id": self.env.ref("base.br").id,
            }
        )
        self.env.user.company_ids |= company_br
        br_fields = set(
            self.env["ir.model.fields"]
            .search(
                [
                    ("model", "in", ["sale.order", "sale.order.line"]),
                    ("modules", "ilike", "l10n_br"),
                ]
            )
            .mapped("name")
        )

        def br_nodes(company):
            arch = etree.fromstring(
                self.env["sale.order"]
                .with_company(company)
                .get_view(view_type="form")["arch"]
            )
            return [
                (node.get("name"), node.get("invisible"), node.get("column_invisible"))
                for node in arch.iter("field")
                if node.get("name") in br_fields
            ]

        self.assertEqual(br_nodes(self.company_data["company"]), br_nodes(company_br))
        order = (
            self.env["sale.order"]
            .sudo()
            .create(
                {
                    "partner_id": self.partner_a.id,
                    "company_id": self.company_data["company"].id,
                }
            )
        )
        self.assertFalse(order.l10n_br_is_br)

    def test_fisc_007_order_list_without_br_column_for_foreign_companies(self):
        """The fiscal operation column needs a Brazilian company selected."""
        from lxml import etree

        company_pe = self.company_data["company"]
        company_br = self.env["res.company"].create(
            {"name": "BR lista", "country_id": self.env.ref("base.br").id}
        )
        self.env.user.company_ids |= company_br
        company_pe.country_id = self.env.ref("base.pe")
        company_pe.account_fiscal_country_id = self.env.ref("base.pe")
        for view in ("sale.view_quotation_tree", "sale.view_order_tree"):
            for allowed, shown in (
                (company_pe.ids, False),
                (company_pe.ids + company_br.ids, True),
            ):
                orders = self.env["sale.order"].with_context(allowed_company_ids=allowed)
                arch = etree.fromstring(
                    orders.get_view(self.env.ref(view).id, "list")["arch"]
                )
                nodes = arch.xpath("//field[@name='fiscal_operation_id']")
                self.assertTrue(nodes)
                for node in nodes:
                    self.assertEqual(not node.get("column_invisible"), shown)

    def test_fisc_005_sale_pdf_independent_of_active_company(self):
        """The printed Peruvian quotation keeps the native taxes cell."""
        company_br = self.env["res.company"].create(
            {
                "name": "TECPORT Brasil (teste pdf)",
                "country_id": self.env.ref("base.br").id,
                "account_fiscal_country_id": self.env.ref("base.br").id,
            }
        )
        self.env.user.company_ids |= company_br
        order = (
            self.env["sale.order"]
            .sudo()
            .create(
                {
                    "partner_id": self.partner_a.id,
                    "company_id": self.company_data["company"].id,
                    "order_line": [
                        (0, 0, {"product_id": self.product_a.id, "product_uom_qty": 1})
                    ],
                }
            )
        )
        Report = self.env["ir.actions.report"].sudo()
        html_pe = Report.with_company(self.company_data["company"])._render_qweb_html(
            "sale.action_report_saleorder", order.ids
        )[0]
        html_br = Report.with_company(company_br)._render_qweb_html(
            "sale.action_report_saleorder", order.ids
        )[0]
        self.assertEqual(html_pe, html_br)
        self.assertNotIn(b"td_taxes_br", html_pe)
        self.assertIn(b'name="td_taxes"', html_pe)
