# Copyright (C) 2009  Renato Lima - Akretion
# Copyright (C) 2012  Raphaël Valyi - Akretion
# License AGPL-3 - See http://www.gnu.org/licenses/agpl-3.0.html
from odoo import _, api, fields, models
from odoo.exceptions import UserError

from odoo.addons.l10n_br_base.list_columns import (
    highlight_company,
    is_br_main_company,
    set_default_columns,
)
from odoo.addons.l10n_br_account.isolation import has_br_company, is_br_company
from odoo.addons.l10n_br_fiscal.view_lock import FISCAL_GROUP, lock_fiscal_fields


class SaleOrder(models.Model):
    _name = "sale.order"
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

    @api.depends(
        "order_line.fiscal_amount_untaxed",
        "order_line.fiscal_amount_tax",
        "order_line.fiscal_amount_total",
    )
    def _compute_amounts(self):
        """
        Use fiscal line amounts for Brazilian sales orders.
        """
        result = super()._compute_amounts()
        for order in self.filtered("fiscal_operation_id"):
            lines = order.order_line
            order.amount_untaxed = sum(lines.mapped("fiscal_amount_untaxed"))
            order.amount_tax = sum(lines.mapped("fiscal_amount_tax"))
            order.amount_total = sum(lines.mapped("fiscal_amount_total"))
        return result

    @api.model
    def _default_fiscal_operation(self):
        # TECPORT isolation: Brazilian default only for a BR owning company
        company = self.env["res.company"].browse(
            self.env.context.get("default_company_id") or self.env.company.id
        )
        if not is_br_company(company):
            return self.env["l10n_br_fiscal.operation"]
        return company.sale_fiscal_operation_id

    @api.model
    def _default_copy_note(self):
        return self.env.company.copy_note

    @api.model
    def _fiscal_operation_domain(self):
        domain = [
            ("fiscal_operation_type", "=", "out"),
            ("state", "=", "approved"),
            ("fiscal_type", "not ilike", "%refund%"),
        ]
        return domain

    company_country_id = fields.Many2one(related="company_id.country_id")

    fiscal_operation_id = fields.Many2one(
        comodel_name="l10n_br_fiscal.operation",
        readonly=True,
        default=_default_fiscal_operation,
        domain=lambda self: self._fiscal_operation_domain(),
    )

    ind_pres = fields.Selection(
        readonly=True,
    )

    copy_note = fields.Boolean(
        string="Copy Sale note on invoice",
        default=_default_copy_note,
    )

    discount_rate = fields.Float(
        string="Discount",
        readonly=True,
    )

    comment_ids = fields.Many2many(
        comodel_name="l10n_br_fiscal.comment",
        relation="sale_order_comment_rel",
        column1="sale_id",
        column2="comment_id",
        string="Comments",
        compute="_compute_comment_ids",
        store=True,
    )

    @api.model
    def _get_fiscal_lines_field_name(self):
        return "order_line"

    l10n_br_is_br = fields.Boolean(
        string="Brazilian document",
        compute="_compute_l10n_br_is_br",
        help="TECPORT isolation: the owning company is Brazilian. Drives the "
        "visibility of every Brazilian element of the form.",
    )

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

    l10n_br_st_warning = fields.Text(compute="_compute_l10n_br_st_warning")

    @api.depends(
        "partner_id",
        "ind_final",
        "company_id",
        "fiscal_operation_id",
        "order_line.product_id",
        "order_line.fiscal_operation_line_id",
    )
    def _compute_l10n_br_st_warning(self):
        """TECPORT: tell what is missing for the DIFAL ST to be computed."""
        agreement = self.env["l10n_br_fiscal.st.agreement"]
        for order in self:
            messages = []
            if (
                is_br_company(order.company_id)
                and order.fiscal_operation_id.fiscal_type == "sale"
                and order.state in ("draft", "sent")
            ):
                no_rule = order.order_line.filtered(
                    lambda ln: ln.product_id
                    and ln.fiscal_operation_id
                    and not ln.fiscal_operation_line_id
                ).product_id
                for product in no_rule:
                    messages.append(
                        _(
                            "%s: nenhuma regra fiscal serve para este produto e "
                            "este cliente. O fiscal precisa conferir o Tipo fiscal "
                            "do produto e o Perfil fiscal do cliente.",
                            product.display_name,
                        )
                    )
                for product in order.order_line.product_id:
                    _taxes, message = agreement._get_difal_st(
                        order.company_id,
                        order.partner_id,
                        product,
                        ind_final=order.ind_final,
                    )
                    if message:
                        messages.append(message)
            order.l10n_br_st_warning = "\n".join(messages) or False

    @api.model
    def _get_view_cache_key(self, view_id=None, view_type="form", **options):
        """Separate cached views whose fiscal line edit mode differs.

        TECPORT isolation: the active company is not part of the key; the
        form is the same for every company and conditions itself on
        ``l10n_br_is_br``.
        """
        key = super()._get_view_cache_key(view_id, view_type, **options)
        if view_type == "list":
            # TECPORT isolation: see _get_view
            return key + (
                has_br_company(self.env.companies),
                is_br_main_company(self.env),
                len(self.env.companies) > 1,
            )
        if view_type != "form":
            return key
        return key + (
            self.env.user.has_group("l10n_br_sale.group_line_fiscal_detail"),
            bool(self.env.context.get("force_line_fiscal_detail_edition")),
            self.env.user.has_group(FISCAL_GROUP),
        )

    @api.model
    def _get_view(self, view_id=None, view_type="form", **options):
        arch, view = super()._get_view(view_id, view_type, **options)
        if view_type == "list" and not has_br_company(self.env.companies):
            # TECPORT isolation: no Brazilian column when no Brazilian company
            # is selected.
            for node in arch.xpath("//field[@name='fiscal_operation_id']"):
                node.set("column_invisible", "1")
        if view_type == "list" and is_br_main_company(self.env):
            set_default_columns(
                arch,
                {"date_order", "create_date", "user_id", "amount_total", "state"},
                fixed_to_hide={"fiscal_operation_id", "company_id"},
            )
            highlight_company(arch, show=len(self.env.companies) > 1)
        if view_type != "form":
            return arch, view
        arch = self.env["sale.order.line"].inject_fiscal_fields(arch)
        for node in arch.xpath("//field[@name='order_line']//group[@name='fiscal_fields']"):
            current = node.get("invisible")
            br_only = "not parent.l10n_br_is_br"
            node.set("invisible", f"({current}) or ({br_only})" if current else br_only)
        # Native totals widget: hidden only on Brazilian orders (TECPORT)
        for tax_totals_node in arch.xpath(
            "//field[@name='tax_totals'][@widget='account-tax-totals-field']"
        ):
            tax_totals_node.set("invisible", "l10n_br_is_br")

        if self.env.user.has_group("l10n_br_sale.group_line_fiscal_detail") or self.env.context.get("force_line_fiscal_detail_edition"):
            for sub_tree_node in arch.xpath("//field[@name='order_line']/list"):
                sub_tree_node.attrib["editable"] = ""

        if not self.env.user.has_group(FISCAL_GROUP):
            # TECPORT: the salesperson picks the operation; the rest is fiscal
            lock_fiscal_fields(
                arch,
                self.env,
                ["//field[@name='order_line']"],
                "parent.l10n_br_is_br",
                ["ind_final", "ind_pres"],
                "l10n_br_is_br",
            )
        return arch, view

    @api.onchange("fiscal_operation_id")
    def _onchange_fiscal_operation_id(self):
        if self.fiscal_operation_id:
            self.fiscal_position_id = self.fiscal_operation_id.fiscal_position_id
        else:
            # Caso de uso onde o Pedido foi criado com a Operação Fiscal tanto
            # no Pedido quanto na Linha, os metodo default podem preencher porém
            # o usuário decide que não deve ter Operação Fiscal e não gerar
            # Documento Fiscal, o caso pode ser visto nos Dados de Demonstração,
            # caso a Operação Fiscal seja apagada e o Pedido já tem linhas é
            # preciso apagar o campo na Linha, sem isso acontece um looping porque
            # ao apagar no Pedido o campo fica invisivel na Linha e quando está
            # visivel ele é requirido.
            for line in self.order_line:
                line.fiscal_operation_id = False

    def _get_invoiceable_lines(self, final=False):
        lines = super()._get_invoiceable_lines(final=final)
        if not self.fiscal_operation_id:
            # O caso Brasil se caracteriza por ter a Operação Fiscal
            return lines
        split_key = self._context.get("document_split_key")
        if not split_key and self._context.get("document_type_id"):
            # callers that still pass only the document type
            split_key = (self._context["document_type_id"],)
        lines_with_fo_line = lines.filtered(lambda ln: ln.fiscal_operation_line_id)
        lines_doc_type = lines_with_fo_line.filtered(
            lambda ln: ln._get_document_split_key()[: len(split_key or ())] == split_key
        )
        other_lines = lines.filtered(lambda ln: ln.is_downpayment or ln.display_type)
        lines_doc_type |= other_lines
        return lines_doc_type

    def _create_invoices(self, grouped=False, final=False, date=None):
        if not self.fiscal_operation_id:
            return super()._create_invoices(grouped=grouped, final=final, date=date)
        lines_with_fiscal_op_line = self.order_line.filtered(
            lambda ln: ln.fiscal_operation_line_id
        )
        # one invoice per fiscal document key
        split_keys = []
        for line in lines_with_fiscal_op_line:
            split_key = line._get_document_split_key()
            if split_key not in split_keys:
                split_keys.append(split_key)

        moves = self.env["account.move"]
        for split_key in split_keys:
            # Um tipo de documento sem nada a faturar deve ser ignorado, e para
            # isso usamos a flag prevista pelo core: comparar a mensagem do
            # UserError nao funciona porque ela e traduzida.
            order = self.with_context(
                document_type_id=split_key[0],
                document_split_key=split_key,
                l10n_br_fiscal_active=True,
                raise_if_nothing_to_invoice=False,
            )
            moves |= super(SaleOrder, order)._create_invoices(
                grouped=grouped, final=final, date=date
            )

        if not moves and self._context.get("raise_if_nothing_to_invoice", True):
            raise UserError(self._nothing_to_invoice_error_message())

        return moves

    def _prepare_invoice(self):
        self.ensure_one()
        result = super()._prepare_invoice()
        if self._context.get("l10n_br_fiscal_active"):
            fiscal_values = self._prepare_br_fiscal_dict()
            # unlike super()._prepare_invoice(), prepare_fiscal_dict doesn't consider
            # partner_invoice_id, so we adjust the partner_id eventually:
            if fiscal_values.get("partner_id") != result.get("partner_id"):
                fiscal_values["partner_id"] = result.get("partner_id")
            result.update(fiscal_values)

            document_type_id = self._context.get("document_type_id")
            if not document_type_id:
                # Quando ocorre esse caso? Os Testes não estão passando aqui
                document_type_id = self.company_id.document_type_id.id

            document_type = self.env["l10n_br_fiscal.document.type"].browse(
                document_type_id
            )

            if document_type:
                result["document_type_id"] = document_type_id
                document_serie = document_type.get_document_serie(
                    self.company_id, self.fiscal_operation_id
                )
                if document_serie:
                    result["document_serie_id"] = document_serie.id

            if self.fiscal_operation_id.journal_id:
                result["journal_id"] = self.fiscal_operation_id.journal_id.id

        return result

    def _get_fiscal_partner(self):
        self.ensure_one()
        partner = super()._get_fiscal_partner()
        # Caso Vendas, a prioridade é do campo informado pelo usuário, quando
        # o Partner tem um contato definido como Tipo Invoice o campo
        # partner_invoice_id é preenchido com esse valor automaticamente
        if partner != self.partner_invoice_id:
            partner = self.partner_invoice_id

        return partner
