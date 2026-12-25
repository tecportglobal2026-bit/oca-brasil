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

    def test_purchase_orders(self):
        # date_order or date_approve: only one of them is displayed
        shown = {"date_order", "date_approve", "user_id", "amount_total", "state"}
        for xmlid in (
            "purchase.purchase_order_kpis_tree",
            "purchase.purchase_order_view_tree",
            "purchase.purchase_order_tree",
        ):
            self._assert_default("purchase.order", xmlid, shown)

    def test_company_highlight(self):
        branch = self.env["res.company"].create(
            {
                "name": "TECPORT BR filial",
                "country_id": self.env.ref("base.br").id,
                "parent_id": self.company_br.id,
            }
        )
        Order = self.env["purchase.order"]
        order = Order.new({"company_id": self.company_br.id})
        self.assertEqual(order.l10n_br_company_name, "TECPORT BR colunas")
        self.assertFalse(order.l10n_br_is_branch)
        self.assertTrue(Order.new({"company_id": branch.id}).l10n_br_is_branch)
        # the form is the same for all: other countries never display it
        self.assertFalse(Order.new({"company_id": self.company_pe.id}).l10n_br_is_br)
        arch = etree.fromstring(
            Order.get_view(self.env.ref("purchase.purchase_order_form").id, "form")["arch"]
        )
        [node] = arch.xpath("//div[@name='l10n_br_company_highlight']")
        self.assertEqual(node.get("invisible"), "not l10n_br_is_br")
        # list: the company in color when more than one is selected
        self.env.user.company_ids |= branch
        self.env.user.groups_id |= self.env.ref("base.group_multi_company")
        both = self.company_br | branch
        self.assertEqual(
            self._columns("purchase.order", "purchase.purchase_order_kpis_tree", both)["company_id"], "show"
        )
        self.assertEqual(
            self._columns("purchase.order", "purchase.purchase_order_kpis_tree", self.company_br)["company_id"],
            "hide",
        )
