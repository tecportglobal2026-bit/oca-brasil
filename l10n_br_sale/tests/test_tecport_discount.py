# Copyright 2026 TECPORT
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).
from odoo import SUPERUSER_ID, Command
from odoo.tests.common import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.addons.l10n_br_account.tests.product_code import ProductCodeMixin


@tagged("post_install", "-at_install", "tecport_isolation")
class TestTecportSaleDiscount(ProductCodeMixin, AccountTestInvoicingCommon):
    country_code = "PE"

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.env.user.groups_id |= (
            cls.env.ref("product.group_product_pricelist")
            | cls.env.ref("sale.group_discount_per_so_line")
            | cls.env.ref("sales_team.group_sale_manager")
        )
        # The feature is read from the superuser
        cls.env["res.users"].browse(SUPERUSER_ID).groups_id |= cls.env.ref(
            "sale.group_discount_per_so_line"
        )
        cls.env.registry.clear_all_caches()
        cls.product = cls.env["product.product"].create(
            {
                "name": "QR59-552K",
                "type": "service",
                "invoice_policy": "order",
                "list_price": 131.36,
                "taxes_id": [Command.clear()],
            }
        )

    def _order(self, pricelist=None, **line_vals):
        vals = {
            "partner_id": self.partner_a.id,
            "company_id": self.company_data["company"].id,
            "order_line": [
                Command.create(
                    {
                        "product_id": self.product.id,
                        "product_uom_qty": 1,
                        "tax_id": [Command.clear()],
                        **line_vals,
                    }
                )
            ],
        }
        if pricelist:
            vals["pricelist_id"] = pricelist.id
        return self.env["sale.order"].sudo().create(vals)

    def _refresh(self):
        self.env.flush_all()
        self.env.invalidate_all()

    def test_order_discount_reaches_the_invoice(self):
        """V:26-0242: the invoice keeps the list price and the 30%."""
        order = self._order(price_unit=131.36, discount=30)
        # Not action_confirm: other modules of the database add rules to it
        order.write({"state": "sale"})
        invoice = order._create_invoices()
        self._refresh()
        line = invoice.invoice_line_ids
        self.assertEqual(line.sale_line_ids, order.order_line)
        self.assertAlmostEqual(line.discount, 30, 2)
        self.assertAlmostEqual(line.price_unit, 131.36, 2)
        self.assertAlmostEqual(line.price_subtotal, 91.95, 2)

    def test_pricelist_discount_on_foreign_order(self):
        pricelist = self.env["product.pricelist"].create(
            {
                "name": "-20%",
                "currency_id": self.company_data["currency"].id,
                "item_ids": [
                    Command.create(
                        {
                            "applied_on": "3_global",
                            "compute_price": "percentage",
                            "percent_price": 20,
                        }
                    )
                ],
            }
        )
        line = self._order(pricelist).order_line
        self._refresh()
        self.assertAlmostEqual(line.discount, 20, 2)

    def test_manual_discount_kept_when_price_changes(self):
        line = self._order(price_unit=131.36, discount=30).order_line
        line.price_unit = 200
        self._refresh()
        self.assertAlmostEqual(line.discount, 30, 2)
        self.assertAlmostEqual(line.price_subtotal, 140, 2)

    def test_brazilian_groups_do_not_change_foreign_orders(self):
        """The groups belong to the user, not to a company."""
        for group in ("group_total_discount", "group_discount_per_value"):
            with self.subTest(group=group):
                self.env.user.groups_id |= self.env.ref(f"l10n_br_sale.{group}")
                self.env.registry.clear_all_caches()
                line = self._order(price_unit=131.36, discount=30).order_line
                self._refresh()
                self.assertAlmostEqual(line.discount, 30, 2)
                self.assertAlmostEqual(line.price_subtotal, 91.95, 2)
