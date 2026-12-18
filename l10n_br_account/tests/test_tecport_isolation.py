# Copyright 2026 TECPORT
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).
"""TECPORT multi-company / multi-country isolation regression tests.

Each test is tagged with the FISC code of the TECPORT guidelines.
A non-Brazilian invoice must behave exactly like it would without OCA,
whatever the user's active company is.
"""

from odoo import Command
from odoo.tests.common import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon

from ..isolation import is_br_company, is_br_record, split_br


@tagged("post_install", "-at_install", "tecport_isolation")
class TestTecportIsolation(AccountTestInvoicingCommon):
    @classmethod
    def setup_company_data(cls, company_name, chart_template=None, **kwargs):
        # Main test company: Peru (non Brazilian), as in TECPORT Peru.
        peru = cls.env.ref("base.pe")
        return super().setup_company_data(
            company_name,
            chart_template,
            country_id=peru.id,
            account_fiscal_country_id=peru.id,
            currency_id=cls.env.ref("base.PEN").id,
            **kwargs,
        )

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company_pe = cls.company_data["company"]
        # Guard: the test company must really be Peruvian, otherwise every
        # isolation test below would silently test a Brazilian company.
        assert cls.company_pe.account_fiscal_country_id.code == "PE", (
            cls.company_pe.account_fiscal_country_id.code
        )
        cls.company_br = cls.env["res.company"].create(
            {
                "name": "TECPORT Brasil (teste isolamento)",
                "country_id": cls.env.ref("base.br").id,
                "account_fiscal_country_id": cls.env.ref("base.br").id,
                "currency_id": cls.env.ref("base.BRL").id,
            }
        )
        cls.env.user.company_ids |= cls.company_br
        # IGV-like tax, price excluded and price included
        cls.igv = cls.env["account.tax"].create(
            {
                "name": "IGV 18% (teste)",
                "amount": 18.0,
                "type_tax_use": "sale",
                "company_id": cls.company_pe.id,
            }
        )
        cls.igv_incl = cls.igv.copy(
            {"name": "IGV 18% incl (teste)", "price_include_override": "tax_included"}
        )

    def _pe_invoice(self, tax, price=100.0, qty=1.0):
        return self.env["account.move"].create(
            {
                "move_type": "out_invoice",
                "company_id": self.company_pe.id,
                "partner_id": self.partner_a.id,
                "invoice_line_ids": [
                    Command.create(
                        {
                            "product_id": self.product_a.id,
                            "price_unit": price,
                            "quantity": qty,
                            "tax_ids": [Command.set(tax.ids)],
                        }
                    )
                ],
            }
        )

    # FISC-002 -------------------------------------------------------------
    def test_fisc_002_owner_company_criterion(self):
        self.assertTrue(is_br_company(self.company_br))
        self.assertFalse(is_br_company(self.company_pe))
        move = self._pe_invoice(self.igv)
        # Active company BR must not turn a Peruvian move into a BR one
        move_br_ctx = move.with_company(self.company_br)
        self.assertFalse(is_br_record(move_br_ctx))
        br, others = split_br(move)
        self.assertFalse(br)
        self.assertEqual(others, move)

    # FISC-001 / FISC-012 / FISC-013 / FISC-016 ------------------------------
    def _assert_standard_totals(self, move, untaxed, tax, total):
        self.assertAlmostEqual(move.amount_untaxed, untaxed, 2)
        self.assertAlmostEqual(move.amount_tax, tax, 2)
        self.assertAlmostEqual(move.amount_total, total, 2)
        summary = move.tax_totals
        self.assertAlmostEqual(summary["base_amount_currency"], untaxed, 2)
        self.assertAlmostEqual(summary["tax_amount_currency"], tax, 2)
        self.assertAlmostEqual(summary["total_amount_currency"], total, 2)
        # Accounting entries consistent with the displayed totals
        tax_lines = move.line_ids.filtered("tax_line_id")
        self.assertAlmostEqual(abs(sum(tax_lines.mapped("balance"))), tax, 2)

    def test_fisc_001_igv_price_excluded(self):
        move = self._pe_invoice(self.igv)
        self._assert_standard_totals(move, 100.0, 18.0, 118.0)

    def test_fisc_016_igv_price_included(self):
        move = self._pe_invoice(self.igv_incl, price=118.0)
        self._assert_standard_totals(move, 100.0, 18.0, 118.0)

    def test_fisc_019_active_company_br_does_not_contaminate(self):
        move = (
            self.env["account.move"]
            .with_company(self.company_br)
            .with_context(allowed_company_ids=[self.company_br.id, self.company_pe.id])
            .create(
                {
                    "move_type": "out_invoice",
                    "company_id": self.company_pe.id,
                    "partner_id": self.partner_a.id,
                    "invoice_line_ids": [
                        Command.create(
                            {
                                "product_id": self.product_a.id,
                                "price_unit": 100.0,
                                "tax_ids": [Command.set(self.igv.ids)],
                            }
                        )
                    ],
                }
            )
        )
        self._assert_standard_totals(move, 100.0, 18.0, 118.0)

    # FISC-015 -------------------------------------------------------------
    def test_fisc_015_no_br_defaults_on_foreign_move(self):
        Move = self.env["account.move"].with_company(self.company_pe)
        defaults = Move.with_context(default_move_type="out_invoice").default_get(
            ["fiscal_operation_type", "issuer", "company_id"]
        )
        self.assertFalse(defaults.get("fiscal_operation_type"))
        self.assertFalse(defaults.get("issuer"))
        move = self._pe_invoice(self.igv)
        self.assertFalse(move.fiscal_operation_id)
        self.assertFalse(move.document_type_id)

    # FISC-020 -------------------------------------------------------------
    def test_fisc_020_mixed_batch_recompute(self):
        move_pe = self._pe_invoice(self.igv)
        lines = move_pe.invoice_line_ids
        # Recompute in a batch together with lines of another move; the
        # Peruvian totals must not change.
        other = self._pe_invoice(self.igv_incl, price=118.0)
        batch = lines | other.invoice_line_ids
        batch._compute_totals()
        self.assertAlmostEqual(lines.price_subtotal, 100.0, 2)
        self.assertAlmostEqual(lines.price_total, 118.0, 2)

    # FISC-009 / FISC-013 --------------------------------------------------
    def test_fisc_009_tax_totals_not_adjusted(self):
        move = self._pe_invoice(self.igv)
        line = move.invoice_line_ids
        self.assertIsNone(line._get_total_for_tax_totals())

    # FISC-017 -------------------------------------------------------------
    def test_fisc_017_tax_totals_write_kept(self):
        move = self._pe_invoice(self.igv)
        totals = dict(move.tax_totals)
        # Writing tax_totals on a non-BR move must reach the standard inverse
        move.write({"tax_totals": totals})
        self._assert_standard_totals(move, 100.0, 18.0, 118.0)

    # FISC-005 / FISC-007 / FISC-018 --------------------------------------
    def test_fisc_005_form_independent_of_active_company(self):
        Move = self.env["account.move"]
        arch_pe = Move.with_company(self.company_pe).get_view(view_type="form")["arch"]
        arch_br = Move.with_company(self.company_br).get_view(view_type="form")["arch"]
        self.assertEqual(arch_pe, arch_br)

    def test_fisc_018_native_totals_kept(self):
        from lxml import etree

        arch = etree.fromstring(
            self.env["account.move"]
            .with_company(self.company_br)
            .get_view(view_type="form")["arch"]
        )
        widgets = arch.xpath(
            "//field[@name='tax_totals'][@widget='account-tax-totals-field']"
        )
        self.assertTrue(widgets, "native tax_totals widget must stay in the form")
        for node in widgets:
            self.assertNotEqual(node.get("invisible"), "1")
        self.assertTrue(
            arch.xpath("//field[@name='invoice_line_ids']/list/field[@name='tax_ids']"),
            "native tax selector must stay in the invoice lines",
        )
