# Copyright 2026 TECPORT
# License AGPL-3 - See http://www.gnu.org/licenses/agpl-3.0.html

from odoo.tests import TransactionCase, tagged

from odoo.addons.l10n_br_purchase.tests.tools import load_purchase_fixture_files


@tagged("post_install", "-at_install", "tecport_isolation")
class TestPurchaseStockCost(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        if not cls.env.ref(
            "l10n_br_purchase.lp_po_only_products", raise_if_not_found=False
        ):
            load_purchase_fixture_files(cls.env)
        cls.order = cls.env.ref("l10n_br_purchase.lp_po_only_products")
        cls.order.with_company(cls.order.company_id).fiscal_operation_id.with_company(
            cls.order.company_id
        ).deductible_taxes = False

    def _expected_cost(self, line):
        """Value of the goods less the recoverable included taxes plus the
        non recoverable taxes charged on top, from the fiscal values."""
        cost = line.price_unit * line.product_qty
        for tax in line.taxes_id:
            fiscal_group = tax.tax_group_id.fiscal_tax_group_id
            value = line[f"{fiscal_group.tax_domain}_value"]
            recoverable = bool(
                tax.invoice_repartition_line_ids.filtered(
                    lambda r: r.repartition_type == "tax"
                ).account_id
            )
            if fiscal_group.tax_include and recoverable:
                cost -= value
            elif not fiscal_group.tax_include and not recoverable:
                cost += value
        return cost / line.product_qty

    def test_br_cost_from_fiscal_taxes(self):
        """The receipt cost follows the fiscal taxes of the line."""
        checked = 0
        for line in self.order.order_line.filtered("taxes_id"):
            cost = line._get_stock_move_price_unit()
            self.assertAlmostEqual(cost, self._expected_cost(line), places=2)
            self.assertNotAlmostEqual(cost, line.price_unit, places=2)
            checked += 1
        self.assertTrue(checked)

    def test_non_br_cost_untouched(self):
        """A purchase of a non Brazilian company keeps the standard cost."""
        company = self.env["res.company"].create(
            {"name": "TECPORT Isolation US", "country_id": self.env.ref("base.us").id}
        )
        partner = self.env["res.partner"].create({"name": "US vendor"})
        product = self.env["product.product"].create(
            {"name": "US part", "default_code": "TEST-ISO-US", "is_storable": True}
        )
        order = (
            self.env["purchase.order"]
            .with_company(company)
            .create(
                {
                    "partner_id": partner.id,
                    "company_id": company.id,
                    "order_line": [
                        (
                            0,
                            0,
                            {
                                "product_id": product.id,
                                "product_qty": 2,
                                "price_unit": 40.0,
                            },
                        )
                    ],
                }
            )
        )
        self.assertEqual(order.order_line._get_stock_move_price_unit(), 40.0)

    def test_ibs_cbs_informative(self):
        """IBS/CBS are informative only when the parameter turns it on."""
        tax = self.env["l10n_br_fiscal.tax"]
        param = self.env["ir.config_parameter"].sudo()
        self.assertFalse(tax._is_informative_tax_domain("cbs"))
        param.set_param("l10n_br_fiscal.ibs_cbs_informative", "True")
        self.assertTrue(tax._is_informative_tax_domain("cbs"))
        self.assertTrue(tax._is_informative_tax_domain("ibs"))
        self.assertFalse(tax._is_informative_tax_domain("icms"))
        self.env["ir.config_parameter"].sudo().set_param(
            "l10n_br_fiscal.ibs_cbs_informative", "False"
        )
        self.assertFalse(tax._is_informative_tax_domain("cbs"))
