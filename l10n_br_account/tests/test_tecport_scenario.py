# Copyright 2026 TECPORT
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).
"""TECPORT Brazilian scenario (FISC-022): the Brazilian features TECPORT
actually uses keep working after the isolation changes.

Scenario modelled on TECPORT BRASIL LTDA / SC:
- Lucro Real, regime normal (CRT 3);
- one branch (filial) that uses the parent company's accounting taxes;
- resale (revenda) of an imported product (origin 1) to a contributor in
  another state: CFOP 6102, interstate ICMS 4%, ICMS included in the price.
"""

from odoo.tests.common import tagged

from .common import AccountMoveBRCommon


@tagged("post_install", "-at_install", "tecport_isolation", "tecport_scenario")
class TestTecportBrazilScenario(AccountMoveBRCommon):
    chart_template = "generic_coa"

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.company_data["company"]
        cls.env["account.chart.template"].load_fiscal_taxes(companies=[cls.company])
        cls.configure_normal_company_taxes()
        cls.company.write({"tax_framework": "3", "profit_calculation": "real"})
        # Branch (filial), like TECPORT BRASIL SC under TECPORT BRASIL LTDA
        cls.branch = cls.env["res.company"].create(
            {
                "name": "TECPORT teste filial SC",
                "parent_id": cls.company.id,
                "country_id": cls.env.ref("base.br").id,
                "state_id": cls.env.ref("base.state_br_sc").id,
            }
        )
        cls.env.user.company_ids |= cls.branch
        # Imported product for resale (TECPORT: fiscal type 00, origin 1)
        # fiscal_type / icms_origin are company dependent (as in TECPORT, where
        # they had to be filled in for the SC separately)
        cls.product_a.with_company(cls.company).write(
            {"fiscal_type": "00", "icms_origin": "1"}
        )
        cls.company.state_id = cls.env.ref("base.state_br_sp")
        # TECPORT companies use the ICMS regulation ("Regulamento do ICMS");
        # it carries the 4% rate for imported goods in interstate sales.
        cls.company.icms_regulation_id = cls.env.ref(
            "l10n_br_fiscal.tax_icms_regulation"
        )
        cls.fiscal_icms = cls.env["l10n_br_fiscal.tax"].search(
            [("tax_group_id", "=", cls.env.ref("l10n_br_fiscal.tax_group_icms").id)],
            limit=1,
        )

    # I3 -----------------------------------------------------------------
    def test_branch_uses_parent_accounting_taxes(self):
        """A branch finds the accounting taxes of its parent company."""
        self.assertTrue(self.fiscal_icms)
        parent_taxes = self.fiscal_icms._account_taxes(company=self.company)
        self.assertTrue(parent_taxes, "parent company must have ICMS account taxes")
        branch_taxes = self.fiscal_icms._account_taxes(company=self.branch)
        self.assertEqual(branch_taxes, parent_taxes)

    # Resale, interstate, imported product ---------------------------------
    def _request_toolbar_in_form_views(self):
        """Work around conflict C4 (mblz_cl_in_invoice_report, Mobilize).

        That module's account.move.get_views reads
        res["views"]["form"]["toolbar"] without checking that the toolbar was
        requested; the browser always asks for it, but Form() in tests does
        not, so it raises KeyError. Asking for the toolbar here changes
        nothing in what is tested.
        """
        Move = type(self.env["account.move"])
        original = Move.get_views

        def get_views(model, views, options=None):
            options = dict(options or {})
            options.setdefault("toolbar", True)
            return original(model, views, options)

        self.patch(Move, "get_views", get_views)

    def test_resale_imported_interstate(self):
        self._request_toolbar_in_form_views()
        move = self.init_invoice(
            "out_invoice",
            products=[self.product_a],
            document_type=self.env.ref("l10n_br_fiscal.document_55"),
            fiscal_operation=self.env.ref("l10n_br_fiscal.fo_venda"),
            fiscal_operation_lines=[self.env.ref("l10n_br_fiscal.fo_venda_revenda")],
        )
        line = move.invoice_line_ids
        # CFOP for resale to another state (partner_a is in RJ)
        self.assertEqual(line.cfop_id.code, "6102")
        # Interstate ICMS for imported goods (origin 1)
        self.assertAlmostEqual(line.icms_percent, 4.0, 2)
        # ICMS is included in the price: it does not increase the total
        self.assertAlmostEqual(move.amount_total, line.price_unit * line.quantity, 2)
        # Accounting taxes are set and the journal entry has tax lines
        self.assertTrue(line.tax_ids, "accounting taxes must be set on the line")
        self.assertTrue(
            move.line_ids.filtered("tax_line_id"),
            "journal entry must contain tax lines",
        )

    # Informative IBS/CBS --------------------------------------------------
    def _ibs_cbs_invoice(self, move_type):
        """Invoice made on the screen, with the operation line of TECPORT (tax
        classification 000001) and accounting taxes for IBS and CBS."""
        ref = self.env.ref
        operation, line = (
            ("fo_venda", "fo_venda_revenda")
            if move_type == "out_invoice"
            else ("fo_compras", "fo_compras_compras_comercializacao")
        )
        operation_line = ref(f"l10n_br_fiscal.{line}")
        operation_line.sudo().tax_classification_id = self.env[
            "l10n_br_fiscal.tax.classification"
        ].search([("code", "=", "000001")], limit=1)
        self._request_toolbar_in_form_views()
        move = self.init_invoice(
            move_type,
            products=[self.product_a],
            document_type=ref("l10n_br_fiscal.document_55"),
            fiscal_operation=ref(f"l10n_br_fiscal.{operation}"),
            fiscal_operation_lines=[operation_line],
            document_number="77" if move_type == "in_invoice" else None,
            document_serie="1" if move_type == "in_invoice" else None,
        )
        line = move.invoice_line_ids
        # always stated in the fiscal document
        self.assertGreater(line.cbs_value, 0)
        self.assertGreater(line.ibs_value, 0)
        self.assertAlmostEqual(sum(move.line_ids.mapped("balance")), 0, 2)
        return move

    def _ibs_cbs_items(self, move):
        return move.line_ids.filtered(
            lambda ln: ln.tax_group_id.fiscal_tax_group_id.tax_domain
            in ("ibs", "cbs")
        )

    def _set_informative(self, value):
        self.env["ir.config_parameter"].sudo().set_param(
            "l10n_br_fiscal.ibs_cbs_informative", value
        )

    def test_informative_ibs_cbs_not_in_the_entry(self):
        self._set_informative("True")
        for move_type in ("out_invoice", "in_invoice"):
            with self.subTest(move_type=move_type):
                move = self._ibs_cbs_invoice(move_type)
                self.assertFalse(self._ibs_cbs_items(move))
                term = move.line_ids.filtered(
                    lambda ln: ln.display_type == "payment_term"
                )
                self.assertAlmostEqual(
                    abs(sum(term.mapped("balance"))), move.amount_total, 2
                )

    def test_informative_ibs_cbs_picked_by_hand(self):
        self._set_informative("True")
        move = self._ibs_cbs_invoice("in_invoice")
        total = move.amount_total
        taxes = self.env["account.tax"].search(
            [
                ("company_id", "=", self.company.id),
                ("type_tax_use", "=", "purchase"),
                ("tax_group_id.fiscal_tax_group_id.tax_domain", "in", ("ibs", "cbs")),
            ]
        )
        self.assertTrue(taxes)
        move.invoice_line_ids.tax_ids |= taxes
        self.assertAlmostEqual(sum(self._ibs_cbs_items(move).mapped("balance")), 0, 2)
        term = move.line_ids.filtered(lambda ln: ln.display_type == "payment_term")
        self.assertAlmostEqual(abs(sum(term.mapped("balance"))), total, 2)

    def test_charged_ibs_cbs_in_the_entry(self):
        """When the taxes start being charged the parameter is turned off."""
        self._set_informative("False")
        move = self._ibs_cbs_invoice("out_invoice")
        line = move.invoice_line_ids
        self.assertAlmostEqual(
            abs(sum(self._ibs_cbs_items(move).mapped("balance"))),
            line.cbs_value + line.ibs_value,
            2,
        )

    # Live footer --------------------------------------------------------
    def test_br_footer_amounts_follow_draft_lines(self):
        self._check_br_footer_live(self.company)

    def test_br_footer_amounts_follow_draft_lines_branch(self):
        """Same for the branch (TECPORT BRASIL SC under the LTDA)."""
        # Only the live footer: posting on the test branch would need a full
        # chart for it (TECPORT's SC was validated in TEST).
        self._check_br_footer_live(self.branch, save=False)

    def _check_br_footer_live(self, company, save=True):
        """The Brazilian footer of a BR invoice without fiscal operation
        (TECPORT before the OCA configuration) shows the totals as soon as a
        line changes, before the invoice is saved, and after each change of a
        saved draft (the footer reads the stored amounts)."""
        from odoo.tests import Form

        self._request_toolbar_in_form_views()

        tax = self.env["account.tax"].create(
            {
                "name": "TECPORT teste 12%",
                "amount": 12,
                "type_tax_use": "sale",
                "company_id": self.company.id,
                "country_id": company.account_fiscal_country_id.id,
                "tax_group_id": self.env["account.tax.group"]
                .create(
                    {
                        "name": "TECPORT teste",
                        "company_id": self.company.id,
                        "country_id": company.account_fiscal_country_id.id,
                    }
                )
                .id,
            }
        )
        journal = self.company_data["default_journal_sale"]
        if "l10n_latam_use_documents" in journal._fields:
            # LATAM document numbering is not what this test checks
            journal.l10n_latam_use_documents = False
        env = self.env(
            context=dict(
                self.env.context,
                allowed_company_ids=[company.id, self.company.id],
                default_company_id=company.id,
                default_fiscal_operation_id=False,
                default_document_type_id=False,
            )
        )
        form = Form(env["account.move"].with_context(default_move_type="out_invoice"))
        form.partner_id = self.partner_a
        with form.invoice_line_ids.new() as line:
            line.product_id = self.product_a
            line.price_unit = 100
            line.tax_ids.clear()
            line.tax_ids.add(tax)
        self.assertFalse(form.fiscal_operation_id)
        self.assertAlmostEqual(form.amount_untaxed, 100)
        self.assertAlmostEqual(form.amount_tax, 12)
        self.assertAlmostEqual(form.amount_total, 112)
        with form.invoice_line_ids.edit(0) as line:
            line.price_unit = 200
        self.assertAlmostEqual(form.amount_total, 224)
        self.assertEqual(form.company_id, company)
        if not save:
            return
        move = form.save()
        self.assertEqual(move.company_id, company)
        self.assertAlmostEqual(move.amount_total, 224)
        form = Form(move)
        with form.invoice_line_ids.edit(0) as line:
            line.quantity = 2
        self.assertAlmostEqual(form.amount_total, 448)
        move = form.save()
        self.assertAlmostEqual(move.amount_total, 448)
        move.action_post()
        self.assertAlmostEqual(move.amount_total, 448)
