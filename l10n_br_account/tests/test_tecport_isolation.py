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
from .product_code import ProductCodeMixin


@tagged("post_install", "-at_install", "tecport_isolation")
class TestTecportIsolation(ProductCodeMixin, AccountTestInvoicingCommon):
    # Odoo 18: the main test company is created by _create_company with the
    # class country; setup_company_data no longer exists.
    country_code = "PE"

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
        """The Brazilian part of the form must not depend on the active company.

        Other localizations may legitimately adapt the form to the active
        company (e.g. a Peruvian column hidden outside Peru); only the fields
        added by the Brazilian modules are compared here.
        """
        from lxml import etree

        br_fields = set(
            self.env["ir.model.fields"]
            .search(
                [
                    ("model", "in", ["account.move", "account.move.line"]),
                    ("modules", "ilike", "l10n_br"),
                ]
            )
            .mapped("name")
        )
        self.assertTrue(br_fields)

        def br_nodes(company):
            arch = etree.fromstring(
                self.env["account.move"]
                .with_company(company)
                .get_view(view_type="form")["arch"]
            )
            return [
                (
                    node.getparent().tag,
                    node.get("name"),
                    node.get("invisible"),
                    node.get("column_invisible"),
                    node.get("readonly"),
                    node.get("required"),
                )
                for node in arch.iter("field")
                if node.get("name") in br_fields
            ]

        self.assertEqual(br_nodes(self.company_pe), br_nodes(self.company_br))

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

    # FISC-005 (lista) / FISC-007 ------------------------------------------
    def test_fisc_007_invoice_list_br_columns_conditioned(self):
        """Brazilian columns of the invoice list are hidden on foreign rows."""
        from lxml import etree

        arch = etree.fromstring(
            self.env["account.move"]
            .with_company(self.company_br)
            .get_view(view_type="list")["arch"]
        )
        nodes = arch.xpath("//field[@name='document_number']")
        self.assertTrue(nodes)
        for node in nodes:
            self.assertIn("l10n_br_is_br", node.get("invisible") or "")

    def test_fisc_007_lists_without_br_elements_for_foreign_companies(self):
        """No Brazilian button or column when no Brazilian company is selected;
        everything is there as soon as one is."""
        from lxml import etree

        both = [self.company_pe.id, self.company_br.id]
        cases = (([self.company_pe.id], False), (both, True), (both[::-1], True))
        # Twice: the second round reads the cached views
        for allowed, shown in cases * 2:
            env = self.env(context=dict(self.env.context, allowed_company_ids=allowed))
            arch = etree.fromstring(env["account.move"].get_view(view_type="list")["arch"])
            self.assertEqual(
                bool(arch.xpath("//header/button[@name='action_check_status']")), shown
            )
            partner_arch = etree.fromstring(
                env["res.partner"].get_view(view_type="list")["arch"]
            )
            for tree, name in (
                (arch, "document_number"),
                (partner_arch, "vat_formatted_cnpj"),
            ):
                nodes = tree.xpath(f"//field[@name='{name}']")
                self.assertTrue(nodes)
                for node in nodes:
                    self.assertEqual(not node.get("column_invisible"), shown, name)
            for node in arch.xpath("//button[@name='open_fiscal_document']"):
                self.assertEqual(not node.get("column_invisible"), shown)
            # the native columns stay
            self.assertTrue(arch.xpath("//field[@name='amount_total_in_currency_signed']"))

    # FISC-005 (PDF) -------------------------------------------------------
    def test_fisc_005_invoice_pdf_independent_of_active_company(self):
        """The printed Peruvian invoice is the same whatever the active
        company, and carries no Brazilian fiscal block."""
        # Rendered in draft: posting would require the e-invoicing data that
        # the Peruvian/Chilean EDI modules demand (conflict C5), which is not
        # what this test is about.
        move = self._pe_invoice(self.igv)
        Report = self.env["ir.actions.report"]
        html_pe = Report.with_company(self.company_pe)._render_qweb_html(
            "account.report_invoice", move.ids
        )[0]
        html_br = Report.with_company(self.company_br)._render_qweb_html(
            "account.report_invoice", move.ids
        )[0]
        self.assertEqual(html_pe, html_br)
        self.assertFalse(move.l10n_br_is_br)
