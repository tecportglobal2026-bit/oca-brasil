# Copyright 2026 TECPORT
# License AGPL-3 - See http://www.gnu.org/licenses/agpl-3.0.html
from lxml import etree

from odoo.tests import Form
from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install", "tecport_isolation")
class TestContactScreens(TransactionCase):
    """The contact and company forms of the other countries stay native."""

    def _arch(self, model, country):
        company = self.env["res.company"].create(
            {"name": f"Tela {model} {country}", "country_id": self.env.ref(f"base.{country}").id}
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

    def test_address_of_child_contacts(self):
        """The dialog of a child contact shows the address, already filled in.
        Only the Brazilian contacts replace it by the zip."""
        names = ("street", "street2", "city", "state_id", "zip", "country_id")
        arch = self._arch("res.partner", "cl")
        forms = arch.xpath("//field[@name='child_ids']/form")
        self.assertEqual(len(forms), 1)
        address = forms[0].xpath(".//div[@name='div_address']")
        self.assertEqual(len(address), 1)
        self.assertEqual(address[0].get("invisible"), "show_l10n_br")
        for name in names:
            field = address[0].xpath(f".//field[@name='{name}']")
            self.assertEqual(len(field), 1, name)
            self.assertNotIn("l10n_br", field[0].get("invisible") or "", name)

        for country, brazilian in (("cl", False), ("pe", False), ("br", True)):
            country = self.env.ref(f"base.{country}")
            state = self.env["res.country.state"].search(
                [("country_id", "=", country.id)], limit=1
            )
            parent = self.env["res.partner"].create(
                {
                    "name": "Empresa",
                    "is_company": True,
                    "street": "Avenida 2474",
                    "city": "Providencia",
                    "state_id": state.id,
                    "country_id": country.id,
                }
            )
            # as on the screen: open the dialog and pick the delivery address
            form = Form(parent)
            with form.child_ids.new() as child:
                child.type = "delivery"
                child.name = "Entrega"
                self.assertEqual(child.show_l10n_br, brazilian)
                self.assertEqual(child.country_id, country)
                if brazilian:
                    # the street may be rebuilt as "street, number"
                    self.assertEqual(child.street.replace(",", ""), "Avenida 2474")
                else:
                    self.assertEqual(child.street, "Avenida 2474")
                    self.assertEqual(child.city, "Providencia")
                self.assertEqual(child.state_id, state)
                shown = not child._get_modifier("country_id", "invisible")
                self.assertEqual(shown, not brazilian)

    def test_bank_screens(self):
        arch = self._arch("res.bank", "cl")
        for name in ("street", "city", "state", "country"):
            self.assertTrue(arch.xpath(f"//field[@name='{name}']"), name)
        br, cl = self.env.ref("base.br"), self.env.ref("base.cl")
        holders = self.env["res.partner"].create(
            [
                {"name": "Titular CL", "country_id": cl.id},
                {"name": "Titular BR", "country_id": br.id},
            ]
        )
        accounts = self.env["res.partner.bank"].create(
            [
                {"acc_number": f"77-{holder.id}", "partner_id": holder.id}
                for holder in holders
            ]
        )
        self.assertEqual(accounts.mapped("show_l10n_br"), [False, True])
        number = self._arch("res.partner.bank", "cl").xpath(
            "//field[@name='acc_number']"
        )
        self.assertEqual(len(number), 1)
        self.assertEqual(number[0].get("required"), "not show_l10n_br")
