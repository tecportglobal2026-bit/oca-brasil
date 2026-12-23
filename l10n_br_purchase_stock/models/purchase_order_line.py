# Copyright 2026 TECPORT
# License AGPL-3 - See http://www.gnu.org/licenses/agpl-3.0.html

from odoo import models

from odoo.addons.l10n_br_account.isolation import is_br_record

from .stock_cost import l10n_br_stock_unit_cost


class PurchaseOrderLine(models.Model):
    _inherit = "purchase.order.line"

    def _l10n_br_use_fiscal_cost(self):
        self.ensure_one()
        return bool(
            is_br_record(self)
            and self.fiscal_operation_line_id
            and self.taxes_id
            and self.product_qty
        )

    def _l10n_br_unit_cost(self):
        """Fiscal unit cost in the order currency and the line UoM."""
        price_unit = self.price_unit * (1 - (self.discount or 0.0) / 100.0)
        return l10n_br_stock_unit_cost(
            self,
            self.taxes_id,
            price_unit,
            self.product_qty,
            self.order_id.currency_id,
            self.order_id.partner_id,
        )

    def _get_gross_price_unit(self):
        """Receipt valuation (stock.move._get_price_unit) uses this price.

        Standard: ``total_void`` of the account taxes without the fiscal
        context (generic rate, recoverable taxes kept in the cost). Brazilian
        line with fiscal operation: the fiscal cost, in order currency and
        product UoM like the standard method.
        """
        self.ensure_one()
        if not self._l10n_br_use_fiscal_cost():
            return super()._get_gross_price_unit()
        price_unit = self._l10n_br_unit_cost()
        if self.product_uom.id != self.product_id.uom_id.id:
            price_unit *= self.product_uom.factor / self.product_id.uom_id.factor
        return price_unit

    def _get_stock_move_price_unit(self):
        """Price written on the stock moves, in company currency."""
        self.ensure_one()
        if not self._l10n_br_use_fiscal_cost():
            return super()._get_stock_move_price_unit()
        order = self.order_id
        price_unit = self._get_gross_price_unit()
        if order.currency_id != order.company_id.currency_id:
            price_unit = order.currency_id._convert(
                price_unit,
                order.company_id.currency_id,
                self.company_id,
                self.date_order or self.env.context.get("date"),
                round=False,
            )
        precision = self.env["decimal.precision"].precision_get("Product Price")
        return round(price_unit, precision)
