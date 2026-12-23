# Copyright 2026 TECPORT
# License AGPL-3 - See http://www.gnu.org/licenses/agpl-3.0.html

from odoo import models
from odoo.tools import float_is_zero

from odoo.addons.l10n_br_account.isolation import is_br_record

from .stock_cost import l10n_br_stock_unit_cost


class AccountMoveLine(models.Model):
    _inherit = "account.move.line"

    def _get_gross_unit_price(self):
        """Unit cost of a vendor bill line, compared with the receipt layer
        for the price difference.

        Brazilian bill line with fiscal operation: the same fiscal cost as
        the purchase line (value - recoverable included taxes + non
        recoverable taxes on top), so that a bill at the order price creates
        no price difference.
        """
        if not (
            is_br_record(self)
            and self.fiscal_operation_line_id
            and self.tax_ids
            and self.move_id.is_purchase_document()
            and not float_is_zero(
                self.quantity, precision_rounding=self.product_uom_id.rounding
            )
        ):
            return super()._get_gross_unit_price()
        if self.discount == 100:
            return 0.0
        price_unit = self.price_unit * (1 - (self.discount or 0.0) / 100.0)
        cost = l10n_br_stock_unit_cost(
            self,
            self.tax_ids,
            price_unit,
            self.quantity,
            self.currency_id,
            self.move_id.partner_id,
        )
        return -cost if self.move_id.move_type == "in_refund" else cost
