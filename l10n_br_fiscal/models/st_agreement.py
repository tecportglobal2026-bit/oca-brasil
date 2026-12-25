# Copyright 2026 TECPORT
# License AGPL-3 - See http://www.gnu.org/licenses/agpl-3.0.html
"""DIFAL ST: which goods, between which states and until when.

A sale for consumption never bears the ICMS ST of a resale. Between two states
it bears the DIFAL, and it is up to the seller to withhold it (DIFAL ST) when an
agreement between the two states puts the goods under tax substitution. The
agreements change several times a year, so they are data and not code.
"""

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

from ..constants.fiscal import (
    CEST_SEGMENT,
    FINAL_CUSTOMER_YES,
    NFE_IND_IE_DEST_1,
    TAX_DOMAIN_ICMS_FCP_ST,
    TAX_DOMAIN_ICMS_ST,
    TAX_DOMAIN_ISSQN,
)

ST_YES = "st"
ST_CHECK = "check"
DIFAL_FISCAL_TYPES = ("sale", "return_in")


class StAgreement(models.Model):
    _name = "l10n_br_fiscal.st.agreement"
    _description = "Acordo de ICMS ST entre estados"
    _inherit = ["mail.thread"]
    _order = "date_end desc, name"

    name = fields.Char(string="Acordo", required=True, tracking=True)
    active = fields.Boolean(string="Ativo", default=True, tracking=True)
    segment = fields.Selection(
        CEST_SEGMENT, string="Segmento", required=True, tracking=True
    )
    state_from_ids = fields.Many2many(
        "res.country.state",
        "l10n_br_st_agreement_state_from_rel",
        "agreement_id",
        "state_id",
        string="Estados de origem",
        domain=[("country_id.code", "=", "BR")],
        required=True,
    )
    state_to_ids = fields.Many2many(
        "res.country.state",
        "l10n_br_st_agreement_state_to_rel",
        "agreement_id",
        "state_id",
        string="Estados de destino",
        domain=[("country_id.code", "=", "BR")],
        required=True,
    )
    date_start = fields.Date(string="Vigente de", tracking=True)
    date_end = fields.Date(string="Vigente até", tracking=True)
    cest_excluded_ids = fields.Many2many(
        "l10n_br_fiscal.cest",
        "l10n_br_st_agreement_cest_excluded_rel",
        "agreement_id",
        "cest_id",
        string="CEST fora do acordo",
    )
    cest_by_ncm_ids = fields.Many2many(
        "l10n_br_fiscal.cest",
        "l10n_br_st_agreement_cest_by_ncm_rel",
        "agreement_id",
        "cest_id",
        string="CEST aplicados só pelo NCM",
        help="Para estes CEST o NCM do produto já basta: a descrição do CEST "
        "cobre o NCM inteiro. Nos demais, o produto precisa ter o CEST "
        "preenchido; até lá, o pedido mostra um aviso.",
    )
    note = fields.Text(string="Observações")
    is_current = fields.Boolean(
        string="Em vigor hoje", compute="_compute_is_current"
    )
    product_to_check_count = fields.Integer(
        string="Produtos a conferir", compute="_compute_product_to_check_count"
    )

    @api.constrains("date_start", "date_end")
    def _check_dates(self):
        for agreement in self:
            if (
                agreement.date_start
                and agreement.date_end
                and agreement.date_end < agreement.date_start
            ):
                raise ValidationError(
                    _("O fim da vigência não pode ser anterior ao início.")
                )

    @api.depends("date_start", "date_end", "active")
    def _compute_is_current(self):
        today = fields.Date.context_today(self)
        for agreement in self:
            agreement.is_current = agreement.active and agreement._is_valid_on(today)

    def _is_valid_on(self, date):
        self.ensure_one()
        return (not self.date_start or self.date_start <= date) and (
            not self.date_end or self.date_end >= date
        )

    def _candidate_cests(self):
        """CEST of the segment of the agreement, except the excluded ones."""
        self.ensure_one()
        return (
            self.env["l10n_br_fiscal.cest"].search([("segment", "=", self.segment)])
            - self.cest_excluded_ids
        )

    def _products_to_check_domain(self):
        self.ensure_one()
        ncms = (self._candidate_cests() - self.cest_by_ncm_ids).ncm_ids
        return [
            ("sale_ok", "=", True),
            ("cest_id", "=", False),
            ("l10n_br_st_checked", "=", False),
            ("ncm_id", "in", ncms.ids),
        ]

    def _compute_product_to_check_count(self):
        for agreement in self:
            agreement.product_to_check_count = self.env[
                "product.template"
            ].search_count(agreement._products_to_check_domain())

    def action_view_products_to_check(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Produtos a conferir: %s", self.name),
            "res_model": "product.template",
            "view_mode": "list,form",
            "views": [
                (
                    self.env.ref("l10n_br_fiscal.product_template_st_check_list").id,
                    "list",
                ),
                (False, "form"),
            ],
            "domain": self._products_to_check_domain(),
        }

    @api.model
    def _in_use(self):
        """The rules only apply once at least one agreement is registered."""
        return bool(self.sudo().search_count([], limit=1))

    @api.model
    def _get_st_status(self, state_from, state_to, product, ncm, cest, date=None):
        """Tell if the goods are under ST from ``state_from`` to ``state_to``.

        :return: ``"st"``; ``"check"`` when the NCM may be under ST but the CEST
            of the product was not informed; ``False`` otherwise.
        """
        date = date or fields.Date.context_today(self)
        agreements = self.sudo().search(
            [
                ("state_from_ids", "in", state_from.ids),
                ("state_to_ids", "in", state_to.ids),
                "|",
                ("date_start", "=", False),
                ("date_start", "<=", date),
                "|",
                ("date_end", "=", False),
                ("date_end", ">=", date),
            ]
        )
        status = False
        for agreement in agreements:
            if cest:
                if (
                    cest.segment == agreement.segment
                    and cest not in agreement.cest_excluded_ids
                ):
                    return ST_YES
                continue
            if not ncm or product.l10n_br_st_checked:
                continue
            if ncm in agreement.cest_by_ncm_ids.ncm_ids:
                return ST_YES
            if self.env["l10n_br_fiscal.cest"].sudo().search_count(
                [
                    ("segment", "=", agreement.segment),
                    ("ncm_ids", "in", ncm.ids),
                    ("id", "not in", agreement.cest_excluded_ids.ids),
                ],
                limit=1,
            ):
                status = ST_CHECK
        return status

    @api.model
    def _get_difal_st(
        self, company, partner, product, ncm=None, cest=None, ind_final=None
    ):
        """DIFAL ST of a sale for consumption to a taxpayer of another state.

        :return: tuple (taxes, message). ``message`` tells the fiscal team what
            is missing for the rule to be applied.
        """
        taxes = self.env["l10n_br_fiscal.tax"]
        state_from = company.state_id
        state_to = partner.state_id
        if (
            ind_final != FINAL_CUSTOMER_YES
            or partner.ind_ie_dest != NFE_IND_IE_DEST_1
            or not product
            or product.tax_icms_or_issqn == TAX_DOMAIN_ISSQN
            or not state_from
            or not state_to
            or state_from == state_to
            or state_to.country_id != state_from.country_id
            or not self._in_use()
        ):
            return taxes, False
        status = self._get_st_status(
            state_from,
            state_to,
            product,
            ncm or product.ncm_id,
            cest or product.cest_id,
        )
        if status != ST_YES and not partner.l10n_br_difal_requested:
            if status == ST_CHECK:
                return taxes, _(
                    "%(product)s: o NCM %(ncm)s pode ter ST para %(state)s. "
                    "O fiscal precisa conferir o CEST do produto.",
                    product=product.display_name,
                    ncm=(ncm or product.ncm_id).code,
                    state=state_to.code,
                )
            return taxes, False
        rate = (
            self.env["l10n_br_fiscal.difal.st.rate"]
            .sudo()
            .search([("state_id", "=", state_to.id)], limit=1)
        )
        if not rate:
            return taxes, _(
                "%(product)s: falta cadastrar a alíquota do DIFAL ST de %(state)s.",
                product=product.display_name,
                state=state_to.code,
            )
        return rate.icmsst_tax_id | rate.icmsfcpst_tax_id, False


class DifalStRate(models.Model):
    _name = "l10n_br_fiscal.difal.st.rate"
    _description = "Alíquota do DIFAL ST por estado de destino"
    _inherit = ["mail.thread"]
    _rec_name = "state_id"
    _order = "state_id"

    state_id = fields.Many2one(
        "res.country.state",
        string="Estado de destino",
        domain=[("country_id.code", "=", "BR")],
        required=True,
        tracking=True,
    )
    active = fields.Boolean(string="Ativo", default=True)
    icmsst_tax_id = fields.Many2one(
        "l10n_br_fiscal.tax",
        string="Alíquota interna (DIFAL ST)",
        domain=[
            ("tax_domain", "=", TAX_DOMAIN_ICMS_ST),
            ("is_difal_st", "=", True),
        ],
        required=True,
        tracking=True,
    )
    icmsfcpst_tax_id = fields.Many2one(
        "l10n_br_fiscal.tax",
        string="FCP ST",
        domain=[("tax_domain", "=", TAX_DOMAIN_ICMS_FCP_ST)],
        tracking=True,
    )

    _sql_constraints = [
        (
            "difal_st_rate_state_uniq",
            "unique (state_id)",
            "Já existe uma alíquota de DIFAL ST para este estado.",
        )
    ]
