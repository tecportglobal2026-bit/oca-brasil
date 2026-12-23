# Copyright 2026 TECPORT
# License AGPL-3 - See http://www.gnu.org/licenses/agpl-3.0.html

from odoo import fields, models
from odoo.tools import float_round

from odoo.addons.l10n_br_account.isolation import is_br_record


class PurchaseOrderLine(models.Model):
    _inherit = "purchase.order.line"

    def _get_stock_move_price_unit(self):
        """Cost of the received goods from the Brazilian fiscal taxes.

        The standard cost is ``total_void`` of the account taxes computed
        without the fiscal context: the generic rate of the account tax is
        used (a "10% IPI" for an IPI of 3.25%) and the recoverable taxes
        included in the price (ICMS, PIS, COFINS) stay in the cost.

        For a line of a Brazilian company with a fiscal operation the cost is
        the value of the goods, less the included taxes that the company
        recovers (account tax with an account on its tax line), plus the
        taxes charged on top that it does not recover (account tax without
        account, as the IPI of a reseller). This is what the vendor bill
        books on the stock input account, so the receipt and the bill match.
        """
        self.ensure_one()
        if not (
            is_br_record(self)
            and self.fiscal_operation_line_id
            and self.taxes_id
            and self.product_qty
        ):
            return super()._get_stock_move_price_unit()
        order = self.order_id
        qty = self.product_qty
        price_unit = self.price_unit * (1 - (self.discount or 0.0) / 100.0)
        result = self.taxes_id.compute_all(
            price_unit,
            currency=order.currency_id,
            quantity=qty,
            product=self.product_id,
            partner=order.partner_id,
            rounding_method="round_globally",
            fiscal_taxes=self.fiscal_tax_ids,
            operation_line=self.fiscal_operation_line_id,
            cfop=self.cfop_id or None,
            ncm=self.ncm_id,
            nbs=self.nbs_id,
            nbm=self.nbm_id,
            cest=self.cest_id,
            discount_value=self.discount_value,
            insurance_value=self.insurance_value,
            other_value=self.other_value,
            ii_customhouse_charges=self.ii_customhouse_charges,
            freight_value=self.freight_value,
            fiscal_price=self.fiscal_price,
            fiscal_quantity=self.fiscal_quantity,
            uot_id=self.uot_id,
            icms_origin=self.icms_origin,
            ind_final=self.ind_final,
        )
        cost = result["total_excluded"]
        for tax in result["taxes"]:
            if tax.get("deductible"):
                continue
            recoverable = bool(tax.get("account_id"))
            if tax.get("tax_include") and recoverable:
                cost -= tax["amount"]
            elif not tax.get("tax_include") and not recoverable:
                cost += tax["amount"]
        # freight, insurance and other costs of the line are part of the cost
        cost += (
            (self.freight_value or 0.0)
            + (self.insurance_value or 0.0)
            + (self.other_value or 0.0)
        )
        price_unit = cost / qty
        if self.product_uom.id != self.product_id.uom_id.id:
            price_unit *= self.product_uom.factor / self.product_id.uom_id.factor
        if order.currency_id != order.company_id.currency_id:
            price_unit = order.currency_id._convert(
                price_unit,
                order.company_id.currency_id,
                self.company_id,
                self.date_order or fields.Date.today(),
                round=False,
            )
        precision = self.env["decimal.precision"].precision_get("Product Price")
        return float_round(price_unit, precision_digits=precision)
