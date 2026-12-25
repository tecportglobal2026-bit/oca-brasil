# Copyright (C) 2009  Renato Lima - Akretion, Gabriel C. Stabel
# Copyright (C) 2012  Raphaël Valyi - Akretion
# License AGPL-3 - See http://www.gnu.org/licenses/agpl-3.0.html

from functools import partial

from odoo import api, fields, models
from odoo.tools import float_is_zero
from odoo.tools.misc import formatLang

from odoo.addons.l10n_br_base.list_columns import (
    highlight_company,
    is_br_main_company,
    set_default_columns,
)
from odoo.addons.l10n_br_account.isolation import is_br_company


class PurchaseOrder(models.Model):
    _name = "purchase.order"
    _inherit = [_name, "l10n_br_fiscal.document.mixin"]

    @api.onchange("company_id")
    def _onchange_company_id_l10n_br_isolation(self):
        """TECPORT isolation: a non-BR order never keeps a BR operation."""
        for order in self:
            if order.fiscal_operation_id and not is_br_company(order.company_id):
                order.fiscal_operation_id = False

    @api.model_create_multi
    def create(self, vals_list):
        orders = super().create(vals_list)
        # TECPORT isolation: the default may have been taken from the active
        # company; drop it when the owning company is not Brazilian.
        foreign = orders.filtered(
            lambda o: o.fiscal_operation_id and not is_br_company(o.company_id)
        )
        if foreign:
            foreign.fiscal_operation_id = False
        return orders

    @api.model
    def _default_fiscal_operation(self):
        # TECPORT isolation: Brazilian default only for a BR owning company
        company = self.env["res.company"].browse(
            self.env.context.get("default_company_id") or self.env.company.id
        )
        if not is_br_company(company):
            return self.env["l10n_br_fiscal.operation"]
        return company.purchase_fiscal_operation_id

    @api.model
    def _fiscal_operation_domain(self):
        domain = [
            ("state", "=", "approved"),
            ("fiscal_type", "in", ("purchase", "other", "purchase_refund")),
        ]
        return domain

    active_company_country_id = fields.Many2one(
        comodel_name="res.country",
        string="Active Company Country",
        default=lambda self: self.env.company.country_id,
    )

    fiscal_operation_id = fields.Many2one(
        comodel_name="l10n_br_fiscal.operation",
        readonly=True,
        default=_default_fiscal_operation,
        domain=lambda self: self._fiscal_operation_domain(),
    )

    comment_ids = fields.Many2many(
        comodel_name="l10n_br_fiscal.comment",
        relation="purchase_order_comment_rel",
        column1="purchase_id",
        column2="comment_id",
        string="Comments",
        compute="_compute_comment_ids",
        store=True,
    )

    l10n_br_is_br = fields.Boolean(
        string="Brazilian document",
        compute="_compute_l10n_br_is_br",
        help="TECPORT isolation: the owning company is Brazilian. Drives the "
        "visibility of every Brazilian element of the form.",
    )

    l10n_br_exchange_rate = fields.Float(
        string="Taxa de câmbio (R$)",
        digits=(16, 6),
        compute="_compute_l10n_br_exchange_rate",
        help="TECPORT: company currency per unit of the document currency, the "
        "way the rate is quoted in Brazil (Odoo stores its inverse). 0 when the "
        "document is in the company currency.",
    )

    @api.depends("currency_rate", "currency_id", "company_id.currency_id")
    def _compute_l10n_br_exchange_rate(self):
        for record in self:
            rate = 0.0
            if (
                is_br_company(record.company_id)
                and record.currency_id
                and record.currency_id != record.company_id.currency_id
                and record.currency_rate
            ):
                rate = 1.0 / record.currency_rate
            record.l10n_br_exchange_rate = rate

    l10n_br_company_name = fields.Char(
        string="Empresa do pedido",
        related="company_id.name",
        help="TECPORT: highlighted on the order, to see at once which company "
        "it belongs to.",
    )

    l10n_br_is_branch = fields.Boolean(
        string="Pedido de filial",
        compute="_compute_l10n_br_is_branch",
    )

    @api.depends("company_id")
    def _compute_l10n_br_is_branch(self):
        for order in self:
            order.l10n_br_is_branch = bool(order.company_id.sudo().parent_id)

    @api.depends("company_id.account_fiscal_country_id", "company_id.country_id")
    def _compute_l10n_br_is_br(self):
        for order in self:
            order.l10n_br_is_br = is_br_company(order.company_id)

    @api.model
    def _get_view_cache_key(self, view_id=None, view_type="form", **options):
        """Separate cached views whose fiscal line edit mode differs.

        TECPORT isolation: the active company is not part of the key; the
        form is the same for every company and conditions itself on
        ``l10n_br_is_br``.
        """
        key = super()._get_view_cache_key(view_id, view_type, **options)
        if view_type == "list":
            return key + (
                is_br_main_company(self.env),
                len(self.env.companies) > 1,
            )
        if view_type != "form":
            return key
        return key + (
            self.env.user.has_group("l10n_br_purchase.group_line_fiscal_detail"),
            bool(self.env.context.get("force_line_fiscal_detail")),
        )

    @api.model
    def _get_view(self, view_id=None, view_type="form", **options):
        arch, view = super()._get_view(view_id, view_type, **options)
        if view_type == "list" and is_br_main_company(self.env):
            for node in arch.xpath("./field[@name='state'][@column_invisible='True']"):
                # the list of confirmed orders only had the billing status
                del node.attrib["column_invisible"]
                node.set("optional", "show")
                node.set("widget", "badge")
            set_default_columns(
                arch,
                {"date_approve", "date_order", "user_id", "amount_total", "state"},
                fixed_to_hide={"fiscal_operation_id", "company_id"},
            )
            highlight_company(arch, show=len(self.env.companies) > 1)
        if view_type != "form":
            return arch, view
        arch = self.env["purchase.order.line"].inject_fiscal_fields(arch)
        for node in arch.xpath("//field[@name='order_line']//group[@name='fiscal_fields']"):
            current = node.get("invisible")
            br_only = "not parent.l10n_br_is_br"
            node.set("invisible", f"({current}) or ({br_only})" if current else br_only)

        if self.env.user.has_group("l10n_br_purchase.group_line_fiscal_detail") or self.env.context.get("force_line_fiscal_detail"):
            for sub_tree_node in arch.xpath("//field[@name='order_line']/list"):
                sub_tree_node.attrib["editable"] = ""

        return arch, view

    @api.onchange("fiscal_operation_id")
    def _onchange_fiscal_operation_id(self):
        self.fiscal_position_id = self.fiscal_operation_id.fiscal_position_id

    @api.model
    def _get_fiscal_lines_field_name(self):
        return "order_line"

    def _prepare_invoice(self):
        self.ensure_one()
        invoice_vals = super()._prepare_invoice()
        # Ensure the invoice partner is resolved via address_get.
        # The core _prepare_invoice uses address_get but in some
        # MRO configurations its result may not reach this override
        # (e.g. when purchase_stock or other modules reshape the
        #  method-resolution chain).  Mirror _get_fiscal_partner
        # below which already applies the same safeguard.
        partner_invoice = self.partner_id.address_get(["invoice"])["invoice"]
        invoice_vals["partner_id"] = partner_invoice
        if self.fiscal_operation_id:
            # O caso Brasil se caracteriza por ter a Operação Fiscal
            document_type_id = (
                self.order_line[0].fiscal_operation_line_id.document_type_id.id
                if self.order_line
                and self.order_line[0].fiscal_operation_line_id.document_type_id
                else (
                    self.fiscal_operation_id.document_type_ids[0].document_type_id.id
                    if self.fiscal_operation_id
                    and self.fiscal_operation_id.document_type_ids
                    else self.company_id.document_type_id.id
                )
            )
            invoice_vals.update(
                {
                    "ind_final": self.ind_final,
                    "fiscal_operation_id": self.fiscal_operation_id.id,
                    "document_type_id": document_type_id,
                }
            )
        return invoice_vals

    @api.depends(
        "order_line.fiscal_amount_untaxed",
        "order_line.fiscal_amount_tax",
        "order_line.fiscal_amount_total",
    )
    def _amount_all(self):
        """Override to use fiscal amounts directly for Brazilian POs.

        Odoo 18's _amount_all recomputes taxes via AccountTax utilities
        from the standard taxes_id field, ignoring Brazilian fiscal taxes.
        For POs with a fiscal operation, we override the computed amounts
        with the fiscal line totals instead, mirroring l10n_br_account's
        _compute_amount override on account.move.
        """
        result = super()._amount_all()
        for order in self.filtered("fiscal_operation_id"):
            lines = order.order_line
            order.amount_untaxed = sum(lines.mapped("fiscal_amount_untaxed"))
            order.amount_tax = sum(lines.mapped("fiscal_amount_tax"))
            order.amount_total = sum(lines.mapped("fiscal_amount_total"))
        return result

    def _amount_by_group(self):
        """Compute tax group totals from fiscal tax IDs.

        Mirror l10n_br_sale's approach: iterate over line.fiscal_tax_ids
        and group computed tax values by tax_group_id.
        """
        for order in self:
            currency = order.currency_id or order.company_id.currency_id
            fmt = partial(
                formatLang,
                self.with_context(lang=order.partner_id.lang).env,
                currency_obj=currency,
            )
            res = {}
            for line in order.order_line:
                taxes = line._compute_taxes(line.fiscal_tax_ids)["taxes"]
                for tax in line.fiscal_tax_ids:
                    computed_tax = taxes.get(tax.tax_domain)
                    pr = order.currency_id.rounding
                    if computed_tax and not float_is_zero(
                        computed_tax.get("tax_value", 0.0),
                        precision_rounding=pr,
                    ):
                        group = tax.tax_group_id
                        res.setdefault(group, {"amount": 0.0, "base": 0.0})
                        res[group]["amount"] += computed_tax.get("tax_value", 0.0)
                        res[group]["base"] += computed_tax.get("base", 0.0)
            res = sorted(res.items(), key=lambda line: line[0].sequence)
            order.amount_by_group = [
                (
                    line[0].name,
                    line[1]["amount"],
                    line[1]["base"],
                    fmt(line[1]["amount"]),
                    fmt(line[1]["base"]),
                    len(res),
                )
                for line in res
            ]

    def _get_fiscal_partner(self):
        self.ensure_one()
        partner = super()._get_fiscal_partner()
        if partner.id != partner.address_get(["invoice"]).get("invoice"):
            partner = self.env["res.partner"].browse(
                partner.address_get(["invoice"]).get("invoice")
            )
        return partner
