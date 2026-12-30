# Copyright 2026 TECPORT
# License AGPL-3 - See http://www.gnu.org/licenses/agpl-3.0.html

from odoo import api, fields, models

from odoo.addons.l10n_br_account.isolation import is_br_record


class AccountMove(models.Model):
    _inherit = "account.move"

    # Card (03, 04) and dynamic Pix (17) are left out on purpose: SEFAZ also
    # asks for the data of the card or Pix transaction, which Odoo doesn't have.
    l10n_br_nfe_payment_method = fields.Selection(
        selection=[
            ("15", "15 - Boleto Bancário"),
            ("20", "20 - Pix (chave ou QR Code estático)"),
            ("18", "18 - Transferência bancária"),
            ("16", "16 - Depósito Bancário"),
            ("01", "01 - Dinheiro"),
        ],
        string="Meio de pagamento na NF-e",
        compute="_compute_l10n_br_nfe_payment_method",
        store=True,
        readonly=False,
        help="Meio de pagamento informado na NF-e. As parcelas e os vencimentos "
        "vêm da condição de pagamento da fatura.",
    )

    @api.depends("company_id")
    def _compute_l10n_br_nfe_payment_method(self):
        """Boleto by default, only in the invoices of the Brazilian companies."""
        for move in self:
            if not is_br_record(move):
                move.l10n_br_nfe_payment_method = False
            elif not move.l10n_br_nfe_payment_method:
                move.l10n_br_nfe_payment_method = "15"
