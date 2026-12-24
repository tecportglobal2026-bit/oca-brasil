# Copyright 2026 TECPORT
# License AGPL-3 - See http://www.gnu.org/licenses/agpl-3.0.html

from unittest.mock import patch

from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install", "tecport_isolation")
class TestPurchaseStockCost(TransactionCase):
    """Self contained: creates its own companies, product and orders (no
    OCA demo data), and replaces the tax engine by known fiscal values, so
    only the cost rule of this module is tested."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.br_company = cls.env["res.company"].create(
            {"name": "TECPORT Cost BR", "country_id": cls.env.ref("base.br").id}
        )
        cls.us_company = cls.env["res.company"].create(
            {"name": "TECPORT Cost US", "country_id": cls.env.ref("base.us").id}
        )
        cls.partner = cls.env["res.partner"].create(
            {"name": "Cost vendor", "country_id": cls.env.ref("base.br").id}
        )
        cls.product = cls.env["product.product"].create(
            {
                "name": "Cost part",
                "default_code": "TEST-COST-BR",
                "is_storable": True,
            }
        )
        cls.operation_line = cls.env.ref(
            "l10n_br_fiscal.fo_compras_compras_comercializacao"
        )

    def _order_line(self, company, qty=10, price=100.0):
        group = self.env["account.tax.group"].create(
            {
                "name": f"Cost group {company.name}",
                "company_id": company.id,
                "country_id": company.country_id.id,
            }
        )
        tax = self.env["account.tax"].create(
            {
                "name": f"Cost tax {company.name}",
                "tax_group_id": group.id,
                "amount": 10.0,
                "type_tax_use": "purchase",
                "company_id": company.id,
                "country_id": company.country_id.id,
            }
        )
        order = (
            self.env["purchase.order"]
            .with_company(company)
            .create(
                {
                    "partner_id": self.partner.id,
                    "company_id": company.id,
                    "order_line": [
                        (
                            0,
                            0,
                            {
                                "product_id": self.product.id,
                                "product_qty": qty,
                                "price_unit": price,
                            },
                        )
                    ],
                }
            )
        )
        line = order.order_line
        line.write({"taxes_id": [(6, 0, tax.ids)]})
        return line

    @staticmethod
    def _fake_compute_all(self, price_unit, currency=None, quantity=1.0, **kw):
        """Fiscal result of R$ 100 x 10: ICMS 180, PIS 16.50, COFINS 76
        included and recovered, IPI 32.50 on top and not recovered, a
        deductible line and an included tax without account (stays in cost).
        """
        total = price_unit * quantity
        return {
            "total_excluded": total,
            "total_included": total + 32.5,
            "total_void": total + 32.5,
            "taxes": [
                {"amount": 180.0, "tax_include": True, "account_id": 1},
                {"amount": 16.5, "tax_include": True, "account_id": 1},
                {"amount": 76.0, "tax_include": True, "account_id": 1},
                {"amount": 32.5, "tax_include": False, "account_id": False},
                {"amount": 9.0, "tax_include": True, "account_id": False},
                {
                    "amount": 50.0,
                    "tax_include": True,
                    "account_id": 1,
                    "deductible": True,
                },
            ],
        }

    def test_br_cost_from_fiscal_taxes(self):
        """BR: value - recovered included taxes + non recovered taxes on top."""
        line = self._order_line(self.br_company)
        line.fiscal_operation_line_id = self.operation_line
        with patch.object(
            type(self.env["account.tax"]), "compute_all", self._fake_compute_all
        ):
            cost = line._get_stock_move_price_unit()
        # (1000 - 180 - 16.50 - 76 + 32.50) / 10
        self.assertAlmostEqual(cost, 76.0, places=2)

    def test_br_receipt_valuation_uses_fiscal_cost(self):
        """The receipt layer is valued at the fiscal cost (the price the
        standard receipt valuation reads is _get_gross_price_unit)."""
        line = self._order_line(self.br_company)
        line.fiscal_operation_line_id = self.operation_line
        with patch.object(
            type(self.env["account.tax"]), "compute_all", self._fake_compute_all
        ):
            self.assertAlmostEqual(line._get_gross_price_unit(), 76.0, places=2)
            self.assertAlmostEqual(
                line._get_stock_move_price_unit(), 76.0, places=2
            )

    def test_non_br_gross_price_untouched(self):
        line = self._order_line(self.us_company, qty=2, price=40.0)
        line.taxes_id = False
        self.assertEqual(line._get_gross_price_unit(), 40.0)

    def test_br_cost_includes_freight(self):
        """Freight, insurance and other costs of the line enter the cost."""
        line = self._order_line(self.br_company)
        line.fiscal_operation_line_id = self.operation_line
        line.write({"freight_value": 20.0, "insurance_value": 5.0, "other_value": 5.0})
        with patch.object(
            type(self.env["account.tax"]), "compute_all", self._fake_compute_all
        ):
            cost = line._get_stock_move_price_unit()
        self.assertAlmostEqual(cost, 79.0, places=2)

    def test_br_without_fiscal_operation_untouched(self):
        """A BR line without fiscal operation keeps the standard cost."""
        line = self._order_line(self.br_company)
        line.fiscal_operation_line_id = False
        with patch.object(
            type(self.env["account.tax"]), "compute_all", self._fake_compute_all
        ):
            # standard Odoo rule: total_void / qty
            self.assertAlmostEqual(line._get_stock_move_price_unit(), 103.25, places=2)

    def test_non_br_cost_untouched(self):
        """A non Brazilian company keeps the standard Odoo cost."""
        line = self._order_line(self.us_company, qty=2, price=40.0)
        line.taxes_id = False
        self.assertEqual(line._get_stock_move_price_unit(), 40.0)

    def test_ibs_cbs_informative(self):
        """IBS/CBS are informative only when the parameter turns it on."""
        tax = self.env["l10n_br_fiscal.tax"]
        param = self.env["ir.config_parameter"].sudo()
        param.set_param("l10n_br_fiscal.ibs_cbs_informative", "False")
        self.assertFalse(tax._is_informative_tax_domain("cbs"))
        param.set_param("l10n_br_fiscal.ibs_cbs_informative", "True")
        self.assertTrue(tax._is_informative_tax_domain("cbs"))
        self.assertTrue(tax._is_informative_tax_domain("ibs"))
        self.assertFalse(tax._is_informative_tax_domain("icms"))
