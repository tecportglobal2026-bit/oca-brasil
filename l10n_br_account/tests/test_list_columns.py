# Copyright 2026 TECPORT
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).
from lxml import etree

from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install", "tecport_isolation")
class TestListColumns(TransactionCase):
    """The default columns only change when the main company is Brazilian."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company_br, cls.company_pe = cls.env["res.company"].create(
            [
                {"name": "TECPORT BR colunas", "country_id": cls.env.ref("base.br").id},
                {"name": "TECPORT PE colunas", "country_id": cls.env.ref("base.pe").id},
            ]
        )
        cls.env.user.company_ids |= cls.company_br | cls.company_pe

    def _columns(self, model, xmlid, companies):
        """Optional columns shown by default, and all of them."""
        arch = etree.fromstring(
            self.env[model]
            .with_context(allowed_company_ids=companies.ids)
            .get_view(self.env.ref(xmlid).id, "list")["arch"]
        )
        return {
            node.get("name"): node.get("optional")
            for node in arch.xpath("./field")
            if node.get("column_invisible") not in ("1", "True")
        }

    def _native(self, xmlid):
        arch = self.env.ref(xmlid)._get_combined_arch()
        return {
            node.get("name"): node.get("optional")
            for node in arch.xpath("./field")
            if node.get("column_invisible") not in ("1", "True")
        }

    def _assert_default(self, model, xmlid, shown):
        found = self._columns(model, xmlid, self.company_br)
        self.assertEqual({n for n, o in found.items() if o == "show"}, shown, xmlid)
        # Brazilian company only as a second company: nothing changes
        for companies in (self.company_pe, self.company_pe | self.company_br):
            found = self._columns(model, xmlid, companies)
            native = self._native(xmlid)
            for name, optional in found.items():
                self.assertEqual(optional, native[name], (xmlid, name))

    def test_invoices(self):
        for xmlid in (
            "account.view_out_invoice_tree",
            "account.view_in_invoice_bill_tree",
        ):
            found = self._columns("account.move", xmlid, self.company_br)
            self.assertEqual(
                {n for n, o in found.items() if o == "show"} - {"document_number"},
                {
                    "invoice_date",
                    "invoice_date_due",
                    "amount_total_in_currency_signed",
                    "status_in_payment",
                },
            )
            self.assertIn("document_number", found)
            self.assertNotEqual(found["document_number"], "hide")
        # the journal entries are not a list of invoices
        self.assertEqual(
            self._columns("account.move", "account.view_move_tree", self.company_br),
            {
                name: optional
                for name, optional in self._columns(
                    "account.move", "account.view_move_tree", self.company_pe
                ).items()
            },
        )
        for companies in (self.company_pe, self.company_pe | self.company_br):
            found = self._columns(
                "account.move", "account.view_out_invoice_tree", companies
            )
            self.assertEqual(found["amount_untaxed_in_currency_signed"], "show")
