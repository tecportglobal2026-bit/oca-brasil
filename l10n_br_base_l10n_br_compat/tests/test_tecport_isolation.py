# Copyright 2026 TECPORT
# License AGPL-3 - See http://www.gnu.org/licenses/agpl-3.0.html
from lxml import etree

from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install", "tecport_isolation")
class TestContactScreens(TransactionCase):
    """The contact and company forms of the other countries stay native."""

    def _arch(self, model, country):
        company = self.env["res.company"].create(
            {"name": f"Tela {country}", "country_id": self.env.ref(f"base.{country}").id}
        )
        self.env.user.company_ids |= company
        records = self.env[model].with_context(allowed_company_ids=company.ids)
        return etree.fromstring(records.get_view(view_type="form")["arch"])

    def test_native_identification_screen(self):
        for xmlid in (
            "l10n_latam_base.view_partner_latam_form",
            "base_vat.view_partner_base_vat_form",
        ):
            self.assertTrue(self.env.ref(xmlid).active)
        arch = self._arch("res.partner", "pe")
        self.assertEqual(len(arch.xpath("//sheet//field[@name='vat'][not(ancestor::list)]")), 1)
        kind = arch.xpath("//field[@name='l10n_latam_identification_type_id']")
        self.assertEqual(len(kind), 1)
        self.assertEqual(kind[0].get("required"), "not show_l10n_br")

    def test_native_defaults_of_child_contacts(self):
        context = self._arch("res.partner", "cl").xpath("//field[@name='child_ids']")[
            0
        ].get("context")
        for key in ("parent_id", "street", "street2", "city", "state_id", "zip"):
            self.assertIn(f"'default_{key}'", context)
        for key in ("country_id", "lang", "user_id", "type"):
            self.assertIn(f"'default_{key}'", context)

    def test_company_city_outside_brazil(self):
        for country in ("cl", "us", "cn"):
            arch = self._arch("res.company", country)
            city = arch.xpath("//field[@name='city']")[0]
            self.assertEqual(city.get("invisible"), "show_l10n_br")
            city_id = arch.xpath("//field[@name='city_id']")[0]
            self.assertEqual(city_id.get("invisible"), "not show_l10n_br")
