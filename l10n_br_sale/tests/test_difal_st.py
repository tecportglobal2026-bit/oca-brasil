# Copyright 2026 TECPORT
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).
from lxml import etree

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import Form, new_test_user, tagged

from odoo.addons.l10n_br_account.tests.common import AccountMoveBRCommon


@tagged("post_install", "-at_install", "tecport_isolation")
class TestDifalSt(AccountMoveBRCommon):
    """DIFAL ST of the sales for consumption, checked against real invoices."""

    chart_template = "generic_coa"

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        ref = cls.env.ref
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True))
        cls.company = cls.company_data["company"]
        cls.env["account.chart.template"].load_fiscal_taxes(companies=[cls.company])
        cls.configure_normal_company_taxes()
        cls.company.write(
            {
                "tax_framework": "3",
                "state_id": ref("base.state_br_sp").id,
                "icms_regulation_id": ref("l10n_br_fiscal.tax_icms_regulation").id,
                "document_type_id": ref("l10n_br_fiscal.document_55").id,
            }
        )
        cls.env["ir.config_parameter"].sudo().set_param(
            "l10n_br_fiscal.ibs_cbs_informative", "True"
        )
        cls.env.user.company_ids |= cls.company
        cls.env.user.company_id = cls.company
        cls.operation = ref("l10n_br_fiscal.fo_venda").copy(
            {"code": "VD-ST", "name": "Venda", "state": "draft", "line_ids": False}
        )
        cfop = cls.env["l10n_br_fiscal.cfop"]
        Line = cls.env["l10n_br_fiscal.operation.line"]
        cls.line_normal = Line.create(
            {
                "name": "Revenda",
                "fiscal_operation_id": cls.operation.id,
                "product_type": "00",
                "cfop_internal_id": cfop.search([("code", "=", "5102")]).id,
                "cfop_external_id": cfop.search([("code", "=", "6102")]).id,
                "state": "approved",
            }
        )
        cls.line_st = Line.create(
            {
                "name": "Revenda ST",
                "fiscal_operation_id": cls.operation.id,
                "product_type": "00",
                "cfop_external_id": cfop.search([("code", "=", "6403")]).id,
                "state": "approved",
            }
        )
        cls.operation.state = "approved"
        cls.agreement_auto = ref("l10n_br_fiscal.st_agreement_41_2008")
        # an agreement in force, that takes the nuts by the NCM alone
        cls.agreement_nuts = cls.env["l10n_br_fiscal.st.agreement"].create(
            {
                "name": "Acordo de teste SP-RJ",
                "segment": "10",
                "state_from_ids": [fields.Command.set(ref("base.state_br_sp").ids)],
                "state_to_ids": [fields.Command.set(ref("base.state_br_rj").ids)],
                "cest_by_ncm_ids": [
                    fields.Command.set(
                        cls.env["l10n_br_fiscal.cest"]
                        .search([("code", "=", "10.058.00")])
                        .ids
                    )
                ],
            }
        )
        cls.agreement_auto.date_end = "2026-09-30"
        cls.customer = cls._create_customer("Cliente RJ", "rj")
        cls.ipi_650 = cls.env["l10n_br_fiscal.tax"].search(
            [("tax_domain", "=", "ipi"), ("percent_amount", "=", 6.5)], limit=1
        )
        cls.nut = cls._new_goods("PORCA", "7318.16.00", cls.ipi_650)
        cls.filter = cls._new_goods("FILTRO", "8421.23.00")
        cls.other = cls._new_goods("PECA", "8431.20.11")

    @classmethod
    def _create_customer(cls, name, state, **vals):
        return cls.env["res.partner"].create(
            {
                "name": name,
                "is_company": True,
                "country_id": cls.env.ref("base.br").id,
                "state_id": cls.env.ref(f"base.state_br_{state}").id,
                "fiscal_profile_id": cls.env.ref(
                    "l10n_br_fiscal.partner_fiscal_profile_cnt"
                ).id,
                "ind_ie_dest": "1",
                "ind_final": "1",
                **vals,
            }
        )

    @classmethod
    def _new_goods(cls, name, ncm_code, ipi=None):
        Ncm = cls.env["l10n_br_fiscal.ncm"]
        ncm = Ncm.search([("code", "=", ncm_code)], limit=1)
        if not ncm:
            ncm = Ncm.create({"code": ncm_code, "name": name})
            cests = cls.env["l10n_br_fiscal.cest"].search([])
            code = ncm_code.replace(".", "")
            for cest in cests:
                codes = (cest.ncms or "").replace(".", "").split(",")
                if any(c and code.startswith(c.strip()) for c in codes):
                    cest.ncm_ids |= ncm
        if ipi:
            ncm.tax_ipi_id = ipi
        return cls.env["product.product"].create(
            {
                "name": name,
                "type": "consu",
                "fiscal_type": "00",
                "icms_origin": "1",
                "tax_icms_or_issqn": "icms",
                "ncm_id": ncm.id,
                "taxes_id": False,
            }
        )

    def _order(self, partner, product, qty=2, price=60.0, **vals):
        return self.env["sale.order"].create(
            {
                "partner_id": partner.id,
                "company_id": self.company.id,
                "fiscal_operation_id": self.operation.id,
                "order_line": [
                    fields.Command.create(
                        {
                            "product_id": product.id,
                            "product_uom_qty": qty,
                            "price_unit": price,
                            "fiscal_operation_id": self.operation.id,
                        }
                    )
                ],
                **vals,
            }
        )

    def assertDifal(self, line, own, base, st, fcp):
        self.assertEqual(line.cfop_id.code, "6403")
        self.assertEqual(line.icms_cst_id.code, "10")
        self.assertAlmostEqual(line.icms_value, own, 2)
        self.assertAlmostEqual(line.icmsst_base, base, 2)
        self.assertAlmostEqual(line.icmsst_value, st, 2)
        self.assertAlmostEqual(line.icmsfcpst_value, fcp, 2)

    def assertNoSt(self, line, cfop="6102"):
        self.assertEqual(line.cfop_id.code, cfop)
        self.assertFalse(line.icmsst_value)
        self.assertFalse(line.icmsfcpst_value)

    def test_nf_4015(self):
        """NF 4015: nut of 120.00 to RJ, total 157.30."""
        order = self._order(self.customer, self.nut)
        line = order.order_line
        self.assertAlmostEqual(line.ipi_value, 7.80, 2)
        self.assertDifal(line, 5.11, 157.29, 26.35, 3.15)
        self.assertAlmostEqual(order.amount_total, 157.30, 2)

    def test_nf_3954(self):
        """NF 3954: IPI 5.2%, total 487.53 (customer who asks for it)."""
        ipi = self.env["l10n_br_fiscal.tax"].search(
            [("tax_domain", "=", "ipi"), ("percent_amount", "=", 5.2)], limit=1
        ) or self.ipi_650.copy({"name": "IPI 5,2% t", "percent_amount": 5.2})
        ring = self._new_goods("ANEL", "4016.93.00", ipi)
        self.customer.l10n_br_difal_requested = True
        order = self._order(self.customer, ring, qty=3, price=125.51)
        self.assertDifal(order.order_line, 15.84, 487.53, 81.67, 9.75)
        self.assertAlmostEqual(order.amount_total, 487.53, 2)

    def test_nf_4044(self):
        """NF 4044: engine of 156,660.00, own ICMS 12%, total 176,744.61."""
        self.customer.l10n_br_difal_requested = True
        no_ipi = self.env.ref("l10n_br_fiscal.tax_ipi_nt")
        engine = self._new_goods("MOTOR", "8408.20.90", no_ipi)
        engine.icms_origin = "0"
        order = self._order(self.customer, engine, qty=1, price=156660)
        self.assertDifal(
            order.order_line, 18799.20, 176744.62, 16549.72, 3534.89
        )
        self.assertAlmostEqual(order.amount_total, 176744.61, 2)

    def test_expired_agreement(self):
        """Auto parts left the ST of SP on 2026-10-01."""
        self.filter.cest_id = self.env["l10n_br_fiscal.cest"].search(
            [("code", "=", "01.037.00")]
        )
        self.assertNoSt(self._order(self.customer, self.filter).order_line)
        self.agreement_auto.date_end = False
        order = self._order(self.customer, self.filter)
        self.assertEqual(order.order_line.cfop_id.code, "6403")
        self.assertTrue(order.order_line.icmsst_value)

    def test_customer_who_asks(self):
        """Goods out of ST: only the customer who asks bears it."""
        self.assertNoSt(self._order(self.customer, self.other).order_line)
        self.customer.l10n_br_difal_requested = True
        line = self._order(self.customer, self.other).order_line
        self.assertEqual(line.cfop_id.code, "6403")
        self.assertTrue(line.icmsst_value)

    def test_where_it_never_applies(self):
        self.customer.l10n_br_difal_requested = True
        inside = self._create_customer("SP", "sp", l10n_br_difal_requested=True)
        self.assertNoSt(self._order(inside, self.nut).order_line, "5102")
        resale = self._create_customer(
            "Revenda", "rj", ind_final="0", l10n_br_difal_requested=True
        )
        self.assertNoSt(self._order(resale, self.nut).order_line)

    def test_warnings(self):
        """What the fiscal team has to complete is shown on the order."""
        self.agreement_auto.date_end = False
        order = self._order(self.customer, self.filter)
        self.assertNoSt(order.order_line)
        self.assertIn("CEST", order.l10n_br_st_warning)
        self.filter.l10n_br_st_checked = True
        order.invalidate_recordset()
        self.assertFalse(order.l10n_br_st_warning)
        minas = self._create_customer("MG", "mg", l10n_br_difal_requested=True)
        order = self._order(minas, self.nut)
        self.assertNoSt(order.order_line)
        self.assertIn("MG", order.l10n_br_st_warning)
        self.assertFalse(self._order(self.customer, self.nut).l10n_br_st_warning)

    def test_new_customer_defaults(self):
        """A new customer of a Brazilian company: taxpayer, final consumer."""
        Partner = self.env["res.partner"]
        customer = {
            "res_partner_search_mode": "customer",
            "default_is_company": True,
            "default_customer_rank": 1,
        }
        supplier = {
            "res_partner_search_mode": "supplier",
            "default_is_company": True,
            "default_supplier_rank": 1,
        }
        form = Form(Partner.with_context(**customer))
        form.name = "Cliente novo"
        partner = form.save()
        self.assertEqual(partner.ind_final, "1")
        self.assertEqual(partner.ind_ie_dest, "1")
        self.assertEqual(partner.tax_framework, "3")
        self.assertEqual(partner.fiscal_profile_id.code, "CNT")
        # the exception is made on the register
        partner.fiscal_profile_id = self.env.ref(
            "l10n_br_fiscal.partner_fiscal_profile_ncn"
        )
        partner.ind_final = "0"
        self.assertEqual((partner.ind_ie_dest, partner.ind_final), ("9", "0"))
        # suppliers and the other countries do not change
        form = Form(Partner.with_context(**supplier))
        form.name = "Fornecedor novo"
        partner = form.save()
        self.assertEqual(partner.ind_final, "0")
        self.assertEqual(partner.fiscal_profile_id.code, "SNC")
        self.assertEqual(Partner.create({"name": "Sem contexto"}).ind_final, "0")
        peru = self.env["res.company"].create(
            {"name": "Peru", "country_id": self.env.ref("base.pe").id}
        )
        self.env.user.company_ids |= peru
        partner = (
            Partner.with_company(peru)
            .with_context(allowed_company_ids=peru.ids, **customer)
            .create({"name": "Cliente Peru", "is_company": True})
        )
        self.assertEqual(partner.ind_final, "0")
        self.assertNotEqual(partner.fiscal_profile_id.code, "CNT")

    def test_product_without_fiscal_type(self):
        """The salesperson cannot pick the line: tell who can fix it."""
        self.other.fiscal_type = False
        order = self._order(self.customer, self.other)
        self.assertFalse(order.order_line.fiscal_operation_line_id)
        self.assertIn("Tipo fiscal", order.l10n_br_st_warning)

    def test_salesperson(self):
        """The salesperson only picks the operation; the rest is computed."""
        user = new_test_user(
            self.env,
            login="vendedor_difal",
            groups="sales_team.group_sale_salesman_all_leads",
            company_id=self.company.id,
            company_ids=[fields.Command.set(self.company.ids)],
        )
        # A module of the group shows purchase orders in the sale order form
        purchase_group = self.env.ref(
            "purchase.group_purchase_user", raise_if_not_found=False
        )
        if purchase_group:
            user.sudo().groups_id |= purchase_group
        arch = etree.fromstring(
            self.env["sale.order"].with_user(user).get_view(view_type="form")["arch"]
        )
        for name in ("fiscal_operation_line_id", "fiscal_tax_ids", "cfop_id"):
            nodes = arch.xpath(f"//field[@name='order_line']//field[@name='{name}']")
            self.assertTrue(nodes)
            for node in nodes:
                readonly = node.get("readonly") or ""
                self.assertTrue(
                    readonly == "1" or "parent.l10n_br_is_br" in readonly, name
                )
        self.assertEqual(
            arch.xpath("//field[@name='ind_final'][not(ancestor::field)]")[0].get(
                "readonly"
            ),
            "l10n_br_is_br",
        )
        form = Form(self.env["sale.order"].with_user(user))
        form.partner_id = self.customer
        form.fiscal_operation_id = self.operation
        with form.order_line.new() as line:
            line.product_id = self.nut
            line.product_uom_qty = 2
            line.price_unit = 60
        with self.assertRaises(AssertionError):
            form.ind_final = "0"
        order = form.save()
        self.assertDifal(order.order_line, 5.11, 157.29, 26.35, 3.15)
        self.assertAlmostEqual(order.amount_total, 157.30, 2)

    def test_fiscal_user_is_not_locked(self):
        arch = etree.fromstring(
            self.env["sale.order"].get_view(view_type="form")["arch"]
        )
        self.assertTrue(self.env.user.has_group("l10n_br_fiscal.group_user"))
        node = arch.xpath("//field[@name='ind_final'][not(ancestor::field)]")[0]
        self.assertFalse(node.get("readonly"))

    def test_invoice(self):
        """The invoice keeps the values and its entry is balanced."""
        order = self._order(self.customer, self.nut)
        # Not action_confirm: other modules of the database add rules to it
        order.write({"state": "sale"})
        order.order_line.qty_delivered = 2
        invoice = order._create_invoices()
        line = invoice.invoice_line_ids
        self.assertDifal(line, 5.11, 157.29, 26.35, 3.15)
        self.assertAlmostEqual(invoice.amount_total, 157.30, 2)
        invoice.action_post()
        self.assertEqual(invoice.state, "posted")
        receivable = invoice.line_ids.filtered(
            lambda ln: ln.account_id.account_type == "asset_receivable"
        )
        self.assertAlmostEqual(sum(receivable.mapped("debit")), 157.30, 2)
        self.assertAlmostEqual(
            sum(invoice.line_ids.mapped("debit")),
            sum(invoice.line_ids.mapped("credit")),
            2,
        )

    def test_supplier_bill_is_not_locked(self):
        user = new_test_user(
            self.env,
            login="faturamento_difal",
            groups="account.group_account_invoice",
            company_id=self.company.id,
            company_ids=[fields.Command.set(self.company.ids)],
        )
        arch = etree.fromstring(
            self.env["account.move"].with_user(user).get_view(view_type="form")["arch"]
        )
        nodes = arch.xpath("//field[@name='invoice_line_ids']//field[@name='cfop_id']")
        self.assertTrue(nodes)
        for node in nodes:
            self.assertIn("parent.move_type in", node.get("readonly"))
            self.assertIn("parent.l10n_br_is_br", node.get("readonly"))

    def test_st_without_accounting_tax_is_refused(self):
        self.env["account.tax.group"].search(
            [
                ("company_id", "=", self.company.id),
                ("fiscal_tax_group_id.tax_domain", "=", "icmsfcpst"),
            ]
        ).fiscal_tax_group_id = False
        order = self._order(self.customer, self.nut)
        # Not action_confirm: other modules of the database add rules to it
        order.write({"state": "sale"})
        order.order_line.qty_delivered = 2
        invoice = order._create_invoices()
        with self.assertRaisesRegex(UserError, "FCP ST"):
            invoice.action_post()
