# Copyright 2026 TECPORT
# License AGPL-3 - See http://www.gnu.org/licenses/agpl-3.0.html

from odoo import fields, models
from odoo.fields import Command

from odoo.addons.l10n_br_account.isolation import is_br_company
from odoo.addons.l10n_br_fiscal.constants.fiscal import (
    DOCUMENT_ISSUER_COMPANY,
    EDOC_PURPOSE_AJUSTE,
    EDOC_PURPOSE_DEVOLUCAO,
    MODELO_FISCAL_NFE,
)

CASH = "0"
TERM = "1"
NO_PAYMENT = "90"
DEFAULT_METHOD = "15"


class FiscalDocument(models.Model):
    _inherit = "l10n_br_fiscal.document"

    def _nfe_payment_move(self):
        """Invoice that commands pag and cobr of this NF-e, if any."""
        self.ensure_one()
        if (
            self.document_type != MODELO_FISCAL_NFE
            or self.issuer != DOCUMENT_ISSUER_COMPANY
            or self.imported_document
        ):
            return self.env["account.move"]
        return self.move_ids.filtered(lambda m: m.l10n_br_is_br)[:1]

    def _prepare_payments_for_nfe(self):
        """NF-e of an invoice: installments, due dates and payment method come
        from the invoice, and are rebuilt every time the XML is generated, so
        that a change in the invoice is not left behind.
        """
        others = self.browse()
        for doc in self:
            move = doc._nfe_payment_move()
            if move:
                values = doc._prepare_nfe_payment_vals(move)
            else:
                values = doc._prepare_nfe_payment_vals_without_invoice()
            if not values:
                others |= doc
                continue
            doc.sudo().write(
                {
                    "nfe40_detPag": [Command.clear()]
                    + [Command.create(vals) for vals in values["detPag"]],
                    "nfe40_dup": [Command.clear()]
                    + [Command.create(vals) for vals in values["dup"]],
                }
            )
        return super(FiscalDocument, others)._prepare_payments_for_nfe()

    def _prepare_nfe_payment_vals_without_invoice(self):
        """Sale NF-e typed in the Fiscal app, without an invoice: the payment
        term of the customer. What the user filled in is kept."""
        self.ensure_one()
        term = self.partner_id.with_company(self.company_id).property_payment_term_id
        total = self.amount_financial_total
        if (
            self.document_type != MODELO_FISCAL_NFE
            or self.issuer != DOCUMENT_ISSUER_COMPANY
            or self.imported_document
            or self.fiscal_operation_type != "out"
            or self.edoc_purpose in (EDOC_PURPOSE_DEVOLUCAO, EDOC_PURPOSE_AJUSTE)
            or self.sudo().nfe40_detPag
            or self.sudo().nfe40_dup
            or not is_br_company(self.company_id)
            or not term
            or not total
        ):
            return False
        issue = fields.Date.context_today(self, self.document_date)
        currency = self.company_id.currency_id
        lines = term._compute_terms(
            date_ref=issue,
            currency=currency,
            company=self.company_id,
            tax_amount=0.0,
            tax_amount_currency=0.0,
            sign=1,
            untaxed_amount=total,
            untaxed_amount_currency=total,
        )["line_ids"]
        by_date = {}
        for line in lines:
            by_date[line["date"]] = (
                by_date.get(line["date"], 0.0) + line["company_amount"]
            )
        if not by_date or max(by_date) <= issue:
            return False
        return {
            "detPag": [
                {
                    "nfe40_indPag": TERM,
                    "nfe40_tPag": DEFAULT_METHOD,
                    "nfe40_vPag": self.nfe40_vNF,
                }
            ],
            "dup": self._split_nfe_installments(by_date, total),
        }

    def _prepare_nfe_payment_vals(self, move):
        self.ensure_one()
        total = self.amount_financial_total
        if (
            move.move_type != "out_invoice"
            or not total
            or self.edoc_purpose in (EDOC_PURPOSE_DEVOLUCAO, EDOC_PURPOSE_AJUSTE)
        ):
            return {
                "detPag": [
                    {
                        "nfe40_indPag": CASH,
                        "nfe40_tPag": NO_PAYMENT,
                        "nfe40_vPag": 0.0,
                    }
                ],
                "dup": [],
            }
        installments = self._prepare_nfe_installments(move, total)
        return {
            "detPag": [
                {
                    # SEFAZ refuses a cash payment with installments (853)
                    "nfe40_indPag": TERM if installments else CASH,
                    "nfe40_tPag": move.l10n_br_nfe_payment_method or DEFAULT_METHOD,
                    "nfe40_vPag": self.nfe40_vNF,
                }
            ],
            "dup": installments,
        }

    def _prepare_nfe_installments(self, move, total):
        """One dup by due date; nothing when it's all due on the invoice date.

        SEFAZ refuses a due date before the issue of the NF-e, so an installment
        already overdue (NF-e issued long after the invoice) is due on issue.

        The amounts are proportional to the installments of the invoice and add
        up exactly to the net amount of the NF-e (SEFAZ rule 851).
        """
        issue = fields.Date.context_today(self, self.document_date)
        terms = move.line_ids.filtered(lambda li: li.display_type == "payment_term")
        invoice_date = move.invoice_date or issue
        if all((line.date_maturity or issue) <= invoice_date for line in terms):
            return []
        by_date = {}
        for line in terms:
            due = max(line.date_maturity or issue, issue)
            by_date[due] = by_date.get(due, 0.0) + abs(line.balance)
        return self._split_nfe_installments(by_date, total)

    def _split_nfe_installments(self, by_date, total):
        balance = sum(by_date.values())
        if not balance:
            return []
        currency = self.company_id.currency_id
        result = []
        remaining = total
        dates = sorted(by_date)
        for number, due in enumerate(dates, start=1):
            if number == len(dates):
                amount = currency.round(remaining)
            else:
                amount = currency.round(total * by_date[due] / balance)
                remaining -= amount
            result.append(
                {
                    # three digits, or SEFAZ refuses the number (852)
                    "nfe40_nDup": f"{number:03d}",
                    "nfe40_dVenc": due,
                    "nfe40_vDup": amount,
                }
            )
        return result

    def _export_many2one(self, field_name, xsd_required, class_obj=None):
        """No cobr at all (not even fat) in the NF-e of an invoice without
        installments: SEFAZ refuses it in a cash payment (853)."""
        if (
            field_name == "nfe40_cobr"
            and not self.sudo().nfe40_dup
            and self._nfe_payment_move()
        ):
            return False
        return super()._export_many2one(field_name, xsd_required, class_obj)
