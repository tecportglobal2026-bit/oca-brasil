# Copyright 2026 TECPORT
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).
from lxml import etree

from odoo.exceptions import ValidationError
from odoo.tests import Form, TransactionCase, tagged


@tagged("post_install", "-at_install", "tecport_isolation")
class TestSameName(TransactionCase):
    """Two companies cannot have the same name, city and state."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.br = cls.env.ref("base.br")
        cls.rj = cls.env.ref("base.state_br_rj")
        cls.sp = cls.env.ref("base.state_br_sp")
        cls.company_br = cls.env["res.company"].create(
            {"name": "BR same name", "country_id": cls.br.id}
        )
        cls.company_pe = cls.env["res.company"].create(
            {"name": "PE same name", "country_id": cls.env.ref("base.pe").id}
        )
        cls.env.user.company_ids |= cls.company_br | cls.company_pe
        cls._set_default_accounts()
        cls.first = cls._new()

    @classmethod
    def _set_default_accounts(cls):
        """The accounts are required in the form, and the company of the test
        has no chart of accounts."""
        if "account.account" not in cls.env:
            return
        for field, account_type, code in (
            ("property_account_receivable_id", "asset_receivable", "TST1"),
            ("property_account_payable_id", "liability_payable", "TST2"),
        ):
            account = (
                cls.env["account.account"]
                .with_company(cls.company_br)
                .create(
                    {
                        "name": field,
                        "code": code,
                        "account_type": account_type,
                        "reconcile": True,
                        "company_ids": [(6, 0, cls.company_br.ids)],
                    }
                )
            )
            cls.env["ir.default"].set(
                "res.partner", field, account.id, company_id=cls.company_br.id
            )

    @classmethod
    def _new(cls, company=None, **vals):
        company = company or cls.company_br
        return (
            cls.env["res.partner"]
            .with_context(allowed_company_ids=company.ids)
            .create(
                {
                    "name": "PORTO TESTE S/A",
                    "legal_name": "PORTO TESTE S/A",
                    "is_company": True,
                    "country_id": cls.br.id,
                    "state_id": cls.rj.id,
                    "city": "ITAGUAI",
                    **vals,
                }
            )
        )

    def test_refused(self):
        with self.assertRaisesRegex(ValidationError, "FILIAL 0002"):
            self._new()
        # accents, case and punctuation do not make them different
        with self.assertRaises(ValidationError):
            self._new(name="Porto Teste SA", city="Itaguaí")
        # neither does an incomplete address
        with self.assertRaises(ValidationError):
            self._new(state_id=False, city=False)

    def test_accepted(self):
        """Another name (same legal name), another city or another state."""
        unit = self._new(name="PORTO TESTE S/A - FILIAL 0002")
        self.assertEqual(unit.legal_name, self.first.legal_name)
        self._new(city="RIO DE JANEIRO")
        self._new(state_id=self.sp.id)
        self._new(is_company=False)
        self._new(parent_id=self.first.id)
        self.first.write({"phone": "123", "city": "Itaguai"})

    def test_archived(self):
        self.first.active = False
        second = self._new()
        with self.assertRaises(ValidationError):
            self.first.with_company(self.company_br).active = True
        second.active = False
        self.first.active = True

    def test_other_countries_are_not_affected(self):
        self._new(company=self.company_pe)
        peru = {"country_id": self.env.ref("base.pe").id, "state_id": False}
        self._new(**peru)
        self._new(**peru)

    def _form(self, company):
        return Form(
            self.env["res.partner"].with_context(
                allowed_company_ids=company.ids,
                default_is_company=True,
                default_country_id=company.country_id.id,
            )
        )

    def test_legal_name_follows_the_name(self):
        form = self._form(self.company_br)
        form.name = "TERMINAL NOVO LTDA"
        self.assertEqual(form.legal_name, "TERMINAL NOVO LTDA")
        # telling the unit apart changes the name only
        form.name = "TERMINAL NOVO LTDA - FILIAL 0002"
        self.assertEqual(form.legal_name, "TERMINAL NOVO LTDA")
        partner = form.save()
        # other modules of the group change the case of the names
        self.assertEqual(partner.name.upper(), "TERMINAL NOVO LTDA - FILIAL 0002")
        self.assertEqual(partner.legal_name.upper(), "TERMINAL NOVO LTDA")

    def test_legal_name_is_never_blank(self):
        # typed at once, with the unit
        form = self._form(self.company_br)
        form.name = "OUTRO TERMINAL S/A - MATRIZ"
        self.assertEqual(form.legal_name, "OUTRO TERMINAL S/A")
        form.legal_name = False
        partner = form.save()
        self.assertEqual(partner.legal_name.upper(), "OUTRO TERMINAL S/A")
        partner.legal_name = "  "
        self.assertEqual(partner.legal_name.upper(), "OUTRO TERMINAL S/A")
        # an old register is completed when it is edited
        self.env.cr.execute(
            "UPDATE res_partner SET legal_name = NULL WHERE id = %s", [partner.id]
        )
        partner.invalidate_recordset()
        partner.zip = "23826-640"
        self.assertEqual(partner.legal_name.upper(), "OUTRO TERMINAL S/A")
        # a hyphen that belongs to the name stays
        form = self._form(self.company_br)
        form.name = "CDI - CONTAINER DEPOT LTDA"
        self.assertEqual(form.legal_name, "CDI - CONTAINER DEPOT LTDA")

    def test_legal_name_of_other_countries(self):
        partner = (
            self.env["res.partner"]
            .with_context(allowed_company_ids=self.company_pe.ids)
            .create(
                {
                    "name": "Cliente Peru",
                    "is_company": True,
                    "country_id": self.company_pe.country_id.id,
                }
            )
        )
        self.assertFalse(partner.legal_name)

    def test_legal_name_without_the_unit(self):
        legal_name = self.env["res.partner"]._l10n_br_legal_name_from
        for name, expected in (
            ("MSC LOGISTICA LTDA. - MEDLOG RJ", "MSC LOGISTICA LTDA."),
            ("MSC LOGISTICA LTDA - MSC PR", "MSC LOGISTICA LTDA"),
            ("TECON S/A - ITAGUAI", "TECON S/A"),
            ("TECON S.A. - RIO - CAIS 2", "TECON S.A."),
            ("OFICINA LTDA - ME", "OFICINA LTDA - ME"),
            ("OFICINA LTDA - ME - FILIAL 2", "OFICINA LTDA - ME"),
            ("PORTO S/A - EM RECUPERACAO JUDICIAL", "PORTO S/A - EM RECUPERACAO JUDICIAL"),
            ("CDI - CONTAINER DEPOT LTDA", "CDI - CONTAINER DEPOT LTDA"),
            ("CASA - PECAS", "CASA - PECAS"),
        ):
            self.assertEqual(legal_name(name), expected)

    def test_cnpj_on_the_card(self):
        def card(companies):
            return (
                self.env["res.partner"]
                .with_context(allowed_company_ids=companies.ids)
                .get_view(self.env.ref("base.res_partner_kanban_view").id, "kanban")
            )["arch"]

        self.assertIn("vat_formatted_cnpj", card(self.company_br))
        self.assertNotIn("vat_formatted_cnpj", card(self.company_pe))

    def test_document_columns_of_the_list(self):
        def columns(companies):
            view = (
                self.env["res.partner"]
                .with_context(allowed_company_ids=companies.ids)
                .get_view(self.env.ref("base.view_partner_tree").id, "list")
            )
            arch = etree.fromstring(view["arch"])
            return {
                node.get("name"): node.get("string")
                for node in arch.xpath("//field[starts-with(@name, 'vat')]")
                if node.get("column_invisible") not in ("1", "True")
            }, len(arch.xpath("//field[@name='vat']"))

        found, vat_columns = columns(self.company_br)
        self.assertEqual(vat_columns, 1)
        self.assertEqual(found["vat_formatted_cnpj"], "CNPJ/CPF")
        self.assertEqual(found["vat"], "Documento (todos os países)")
        found, vat_columns = columns(self.company_pe)
        self.assertEqual(vat_columns, 1)
        self.assertNotIn("vat_formatted_cnpj", found)
        self.assertNotEqual(found["vat"], "Documento (todos os países)")
