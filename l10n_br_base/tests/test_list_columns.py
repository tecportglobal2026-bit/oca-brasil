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

    def test_contacts(self):
        self._assert_default(
            "res.partner",
            "base.view_partner_tree",
            {"vat_formatted_cnpj", "city", "state_id"},
        )
        found = self._columns("res.partner", "base.view_partner_tree", self.company_br)
        # The name is display_name in the databases with other modules
        fixed = {n for n, o in found.items() if not o}
        self.assertEqual(len(fixed), 1)
        self.assertLessEqual(fixed, {"complete_name", "display_name"})

    def test_list_instead_of_cards(self):
        action = self.env["ir.actions.act_window"].create(
            {
                "name": "Clientes",
                "res_model": "res.partner",
                "view_mode": "kanban,list,form",
            }
        )

        def modes(companies):
            values = action.with_context(
                allowed_company_ids=companies.ids
            )._get_action_dict()
            return [mode for _view_id, mode in values["views"]], values["view_mode"]

        self.assertEqual(
            modes(self.company_br), (["list", "kanban", "form"], "list,kanban,form")
        )
        for companies in (self.company_pe, self.company_pe | self.company_br):
            self.assertEqual(
                modes(companies), (["kanban", "list", "form"], "kanban,list,form")
            )
        self.assertEqual(action.view_mode, "kanban,list,form")
        # boards that work by cards stay as they are
        action.res_model = "res.country"
        self.assertEqual(modes(self.company_br)[0][0], "kanban")
