# Copyright 2026 TECPORT
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).
"""The native discount of the invoice line in companies of other countries.

Production case V:26-0242 (30/12/2026): 131.36 with 30% and IGV 18% is 108.50,
and was invoiced 155.00.
"""

from lxml import etree

from odoo import Command
from odoo.tests.common import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon

from .product_code import ProductCodeMixin


@tagged("post_install", "-at_install", "tecport_isolation")
class TestTecportDiscount(ProductCodeMixin, AccountTestInvoicingCommon):
    country_code = "PE"

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company_pe = cls.company_data["company"]
        cls.company_br = cls.env["res.company"].create(
            {
                "name": "TECPORT Brasil (teste desconto)",
                "country_id": cls.env.ref("base.br").id,
                "account_fiscal_country_id": cls.env.ref("base.br").id,
            }
        )
        cls.env.user.company_ids |= cls.company_br
        cls.igv = {
            use: cls.env["account.tax"].create(
                {
                    "name": f"IGV desconto {use}",
                    "amount": 18.0,
                    "type_tax_use": use,
                    "company_id": cls.company_pe.id,
                }
            )
            for use in ("sale", "purchase")
        }

    def _move(self, move_type="out_invoice", discount=30.0, env=None):
        use = "sale" if move_type.startswith("out") else "purchase"
        return (env or self.env)["account.move"].create(
            {
                "move_type": move_type,
                "company_id": self.company_pe.id,
                "partner_id": self.partner_a.id,
                "invoice_date": "2026-12-30",
                "invoice_line_ids": [
                    Command.create(
                        {
                            "product_id": self.product_a.id,
                            "quantity": 1,
                            "price_unit": 131.36,
                            "discount": discount,
                            "tax_ids": [Command.set(self.igv[use].ids)],
                        }
                    )
                ],
            }
        )

    def _check(self, move, discount, untaxed, total):
        self.env.flush_all()
        self.env.invalidate_all()
        line = move.invoice_line_ids
        self.assertAlmostEqual(line.discount, discount, 2)
        self.assertAlmostEqual(line.price_unit, 131.36, 2)
        self.assertAlmostEqual(move.amount_untaxed, untaxed, 2)
        self.assertAlmostEqual(move.amount_total, total, 2)
        self.assertFalse(move.fiscal_document_id)

    def test_discount_kept_on_create(self):
        for move_type in ("out_invoice", "in_invoice", "out_refund", "in_refund"):
            with self.subTest(move_type=move_type):
                self._check(self._move(move_type), 30, 91.95, 108.50)

    def test_discount_limits(self):
        self._check(self._move(discount=0), 0, 131.36, 155.00)
        self._check(self._move(discount=100), 100, 0, 0)

    def test_discount_kept_when_line_changes(self):
        move = self._move()
        line = move.invoice_line_ids
        move.write({"invoice_line_ids": [Command.update(line.id, {"discount": 10})]})
        self._check(move, 10, 118.22, 139.50)
        move.write({"invoice_line_ids": [Command.update(line.id, {"quantity": 2})]})
        self._check(move, 10, 236.45, 279.01)

    def test_discount_with_brazilian_active_company(self):
        env = self.env(
            context=dict(
                self.env.context,
                allowed_company_ids=[self.company_br.id, self.company_pe.id],
            )
        )
        self._check(self._move(env=env), 30, 91.95, 108.50)

    def test_discount_kept_on_copy_and_reversal(self):
        move = self._move()
        self._check(move.copy(), 30, 91.95, 108.50)
        # The invoice is not posted: the EDI of Peru asks for documents. It
        # gets a number because the Peruvian modules read it in the credit note
        move.name = "F F001-00000001"
        # The
        # credit note needs its own LATAM document type.
        credit_type = self.env["l10n_latam.document.type"].search(
            [
                ("internal_type", "=", "credit_note"),
                ("country_id", "=", self.env.ref("base.pe").id),
            ],
            limit=1,
        )
        refund = move._reverse_moves([{"l10n_latam_document_type_id": credit_type.id}])
        self._check(refund, 30, 91.95, 108.50)

    def test_discount_editable_in_the_form(self):
        self.assertFalse(self.env["account.move.line"]._fields["discount"].readonly)
        arch = etree.fromstring(self.env["account.move"].get_view(view_type="form")["arch"])
        base = "//field[@name='invoice_line_ids']"
        in_list = arch.xpath(f"{base}/list/field[@name='discount']")[0]
        self.assertEqual(in_list.get("readonly"), "parent.l10n_br_is_br")
        in_form = arch.xpath(f"{base}/form//field[@name='discount']")[0]
        self.assertEqual(in_form.get("invisible"), "parent.l10n_br_is_br")
