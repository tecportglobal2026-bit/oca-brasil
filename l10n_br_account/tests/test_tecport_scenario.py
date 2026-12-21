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
