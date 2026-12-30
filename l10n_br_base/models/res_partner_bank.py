# Copyright (C) 2009 Gabriel C. Stabel
# Copyright (C) 2009 Renato Lima (Akretion)
# Copyright (C) 2012 Raphaël Valyi (Akretion)
# License AGPL-3 - See http://www.gnu.org/licenses/agpl-3.0.html

from odoo import api, fields, models
from odoo.exceptions import UserError

BANK_ACCOUNT_TYPE = [
    ("01", "Conta corrente individual"),
    ("02", "Conta poupança individual"),
    ("03", "Conta depósito judicial/Depósito em consignação individual"),
    ("11", "Conta corrente conjunta"),
    ("12", "Conta poupança conjunta"),
    ("13", "Conta depósito judicial/Depósito em consignação conjunta"),
]

TRANSACTIONAL_ACCOUNT_TYPE = [
    ("checking", "Checking Account (Conta Corrente)"),
    ("saving", "Saving Account (Conta Poupança)"),
    ("payment", "Prepaid Payment Account (Conta Pagamento)"),
]


class ResPartnerBank(models.Model):
    """Adiciona campos necessários para o cadastramentos de contas
    bancárias no Brasil."""

    _inherit = "res.partner.bank"

    bank_account_type = fields.Selection(
        selection=BANK_ACCOUNT_TYPE,
        default="01",
    )

    transactional_acc_type = fields.Selection(
        selection=TRANSACTIONAL_ACCOUNT_TYPE,
        string="Account Type",
        help="Type of transactional account, classification used in "
        "the Brazilian instant payment system (PIX)",
    )

    partner_pix_ids = fields.One2many(
        comodel_name="res.partner.pix",
        inverse_name="partner_bank_id",
        string="Pix Keys",
    )

    acc_number = fields.Char(
        string="Account Number",
        size=64,
        required=False,
    )

    acc_number_dig = fields.Char(
        string="Account Digit",
        size=8,
    )

    bra_number = fields.Char(
        string="Bank Branch",
        size=8,
    )

    bra_number_dig = fields.Char(
        string="Bank Branch Digit",
        size=8,
    )

    bra_bank_bic = fields.Char(
        string="BIC/Swift Final Code.",
        size=3,
        help="Last part of BIC/Swift Code.",
    )

    company_country_id = fields.Many2one(
        comodel_name="res.country",
        string="Company Country",
        related="company_id.country_id",
    )

    show_l10n_br = fields.Boolean(compute="_compute_show_l10n_br")

    @api.depends("company_id.country_id", "partner_id.country_id")
    @api.depends_context("company")
    def _compute_show_l10n_br(self):
        """TECPORT isolation: is it an account of Brazil? Its company or its
        holder tells; without them, the main company of the user."""
        for bank in self:
            country = bank.company_id.country_id or bank.partner_id.country_id
            bank.show_l10n_br = (country or self.env.company.country_id).code == "BR"

    @api.model
    def _l10n_br_has_br_company(self):
        return "BR" in self.env.companies.sudo().mapped("country_id.code")

    @api.model
    def _get_view_cache_key(self, view_id=None, view_type="form", **options):
        key = super()._get_view_cache_key(view_id, view_type, **options)
        if view_type == "list":
            return key + (self._l10n_br_has_br_company(),)
        return key

    @api.model
    def _get_view(self, view_id=None, view_type="form", **options):
        """TECPORT isolation: no Brazilian columns without a BR company."""
        arch, view = super()._get_view(view_id, view_type, **options)
        if view_type == "list" and not self._l10n_br_has_br_company():
            for name in ("acc_number_dig", "bra_number", "bra_number_dig"):
                for node in arch.xpath(f"//field[@name='{name}']"):
                    node.set("column_invisible", "1")
        return arch, view

    @api.constrains("bra_number")
    def _check_bra_number(self):
        for bank in self:
            if bank.bank_id.code_bc and bank.bra_number and len(bank.bra_number) > 4:
                raise UserError(self.env._("Bank branch code must be four characters."))

    @api.constrains(
        "transactional_acc_type",
        "bank_id",
        "acc_number",
        "bra_number",
        "acc_number_dig",
    )
    def _check_transc_acc_type(self):
        for rec in self:
            if rec.transactional_acc_type:
                if not rec.bank_id or not rec.bank_id.code_bc or not rec.acc_number:
                    raise UserError(
                        self.env._(
                            "a transactional account must contain the bank "
                            "information (code_bc) and the account number"
                        )
                    )
            if rec.transactional_acc_type in ["checking", "saving"]:
                if not rec.bra_number or not rec.acc_number_dig:
                    raise UserError(
                        self.env._(
                            "A Checking Account or Saving Account transactional account"
                            " must contain the branch number and the account"
                            " verification digit."
                        )
                    )
