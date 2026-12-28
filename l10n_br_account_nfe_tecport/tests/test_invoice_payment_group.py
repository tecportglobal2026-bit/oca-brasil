# Copyright 2026 TECPORT
# License AGPL-3 - See http://www.gnu.org/licenses/agpl-3.0.html

from dateutil.relativedelta import relativedelta
from erpbrasil.assinatura import misc

from odoo import Command, fields
from odoo.tests.common import tagged

from odoo.addons.l10n_br_account.tests.common import AccountMoveBRCommon


@tagged("post_install", "-at_install", "tecport_isolation", "tecport_payment")
class TestInvoicePaymentGroup(AccountMoveBRCommon):
    chart_template = "generic_coa"

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.company_data["company"]
        cls.env["account.chart.template"].load_fiscal_taxes(companies=[cls.company])
        cls.configure_normal_company_taxes()
        cls.product_a.with_company(cls.company).fiscal_type = "00"
        cls.company.processador_edoc = "oca"
        cls.env.user.groups_id |= cls.env.ref(
            "l10n_br_fiscal.group_manager"
        ) | cls.env.ref("l10n_br_nfe.group_manager")
        cls.today = fields.Date.context_today(cls.env.user)
        cls.d28 = cls._term([(100, 28)])
        cls.d28_56_84 = cls._term([(33.33, 28), (33.33, 56), (33.34, 84)])
        cls.now = cls._term([(100, 0)])

    @classmethod
    def _term(cls, lines):
        return cls.env["account.payment.term"].create(
            {
                "name": f"TECPORT {lines}",
                "line_ids": [
                    Command.create(
                        {"value": "percent", "value_amount": pct, "nb_days": days}
                    )
                    for pct, days in lines
                ],
            }
        )

    def _invoice(self, term, price=100.0):
        Move = type(self.env["account.move"])
        original = Move.get_views

        def get_views(model, views, options=None):
            return original(model, views, dict(options or {}, toolbar=True))

        self.patch(Move, "get_views", get_views)
        move = self.init_invoice(
            "out_invoice",
            products=[self.product_a],
            document_type=self.env.ref("l10n_br_fiscal.document_55"),
            fiscal_operation=self.env.ref("l10n_br_fiscal.fo_venda"),
            fiscal_operation_lines=[self.env.ref("l10n_br_fiscal.fo_venda_revenda")],
        )
        move.invoice_line_ids.price_unit = price
        move.invoice_date = self.today
        move.invoice_payment_term_id = term
        return move

    def _doc(self, move):
        doc = move.fiscal_document_id.sudo()
        doc.document_number = "1"
        doc._prepare_payments_for_nfe()
        return doc

    def _xml(self, doc):
        return doc.serialize()[0].to_xml()

    def test_28_days(self):
        move = self._invoice(self.d28)
        doc = self._doc(move)
        self.assertEqual(doc.nfe40_detPag.mapped("nfe40_indPag"), ["1"])
        self.assertEqual(doc.nfe40_detPag.nfe40_tPag, "15")
        self.assertAlmostEqual(doc.nfe40_detPag.nfe40_vPag, doc.nfe40_vNF, 2)
        self.assertFalse(doc.nfe40_detPag.nfe40_dPag)
        self.assertEqual(doc.nfe40_dup.nfe40_nDup, "001")
        self.assertEqual(
            doc.nfe40_dup.nfe40_dVenc, self.today + relativedelta(days=28)
        )
        self.assertAlmostEqual(doc.nfe40_dup.nfe40_vDup, doc.nfe40_vLiq, 2)
        xml = self._xml(doc)
        self.assertIn("<nDup>001</nDup>", xml)
        self.assertIn("<indPag>1</indPag>", xml)
        self.assertIn("<tPag>15</tPag>", xml)
        self.assertNotIn("<dPag>", xml)

    def test_three_installments_add_up(self):
        doc = self._doc(self._invoice(self.d28_56_84, price=1000.01))
        dups = doc.nfe40_dup.sorted("nfe40_nDup")
        self.assertEqual(dups.mapped("nfe40_nDup"), ["001", "002", "003"])
        self.assertEqual(
            dups.mapped("nfe40_dVenc"),
            [self.today + relativedelta(days=n) for n in (28, 56, 84)],
        )
        self.assertAlmostEqual(sum(dups.mapped("nfe40_vDup")), doc.nfe40_vLiq, 2)

    def test_change_is_followed(self):
        """Back to draft and another term: nothing old is left in the NF-e."""
        move = self._invoice(self.d28_56_84)
        doc = self._doc(move)
        self.assertEqual(len(doc.nfe40_dup), 3)
        move.invoice_payment_term_id = self.d28
        move.l10n_br_nfe_payment_method = "20"
        doc._prepare_payments_for_nfe()
        self.assertEqual(len(doc.nfe40_dup), 1)
        self.assertEqual(doc.nfe40_detPag.mapped("nfe40_tPag"), ["20"])

    def test_cash_has_no_cobr(self):
        doc = self._doc(self._invoice(self.now))
        self.assertEqual(doc.nfe40_detPag.nfe40_indPag, "0")
        self.assertFalse(doc.nfe40_dup)
        self.assertNotIn("<cobr>", self._xml(doc))

    def test_return_has_no_payment(self):
        move = self._invoice(self.d28)
        move.fiscal_document_id.edoc_purpose = "4"
        doc = self._doc(move)
        self.assertEqual(doc.nfe40_detPag.nfe40_tPag, "90")
        self.assertFalse(doc.nfe40_dup)
        self.assertNotIn("<cobr>", self._xml(doc))

    def test_overdue_is_due_on_issue(self):
        """NF-e issued after the due date: still in installments, due on issue."""
        move = self._invoice(self.d28)
        move.invoice_date = self.today - relativedelta(days=60)
        doc = self._doc(move)
        self.assertEqual(doc.nfe40_detPag.nfe40_indPag, "1")
        self.assertEqual(doc.nfe40_dup.nfe40_dVenc, self.today)

    def test_post_and_repost(self):
        """The real flow: post, back to draft, another term, post again."""
        self.company.certificate_id = self.env["certificate.certificate"].sudo().create(
            {
                "name": "TECPORT teste",
                "content_format": "pkcs12",
                "pkcs12_password": "123456",
                "content": misc.create_fake_certificate_file(
                    valid=True,
                    passwd="123456",
                    issuer="EMISSOR A TESTE",
                    country="BR",
                    subject="CERTIFICADO VALIDO TESTE",
                ),
                "company_id": self.company.id,
            }
        )
        move = self._invoice(self.d28_56_84)
        move.action_post()
        self.assertEqual(move.state, "posted")
        doc = move.fiscal_document_id.sudo()
        maturities = move.line_ids.filtered(
            lambda li: li.display_type == "payment_term"
        ).mapped("date_maturity")
        self.assertEqual(sorted(maturities), sorted(doc.nfe40_dup.mapped("nfe40_dVenc")))
        self.assertEqual(len(maturities), 3)
        move.button_draft()
        move.invoice_payment_term_id = self.d28
        move.action_post()
        self.assertEqual(
            doc.nfe40_dup.mapped("nfe40_dVenc"),
            [self.today + relativedelta(days=28)],
        )
        self.assertEqual(doc.nfe40_detPag.mapped("nfe40_indPag"), ["1"])

    def test_note_without_invoice_uses_customer_term(self):
        """NF-e typed in the Fiscal app: the 28 days of the customer."""
        move = self._invoice(self.d28)
        doc = move.fiscal_document_id.sudo()
        self.partner_a.with_company(self.company).property_payment_term_id = self.d28
        self.patch(type(doc), "_nfe_payment_move", lambda d: d.env["account.move"])
        doc.document_number = "1"
        doc._prepare_payments_for_nfe()
        self.assertEqual(doc.nfe40_detPag.nfe40_indPag, "1")
        self.assertEqual(doc.nfe40_detPag.nfe40_tPag, "15")
        self.assertAlmostEqual(doc.nfe40_detPag.nfe40_vPag, doc.nfe40_vNF, 2)
        self.assertEqual(doc.nfe40_dup.nfe40_nDup, "001")
        self.assertEqual(
            doc.nfe40_dup.nfe40_dVenc, self.today + relativedelta(days=28)
        )
        # What the user changes is kept
        doc.nfe40_dup.nfe40_dVenc = self.today + relativedelta(days=45)
        doc._prepare_payments_for_nfe()
        self.assertEqual(
            doc.nfe40_dup.nfe40_dVenc, self.today + relativedelta(days=45)
        )

    def test_invoice_brings_customer_term(self):
        """The invoice comes with the term of the customer, without typing."""
        self.partner_a.with_company(self.company).property_payment_term_id = self.d28
        move = self.env["account.move"].create(
            {"move_type": "out_invoice", "partner_id": self.partner_a.id}
        )
        self.assertEqual(move.invoice_payment_term_id, self.d28)
