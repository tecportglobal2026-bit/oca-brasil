# Copyright 2026 TECPORT
# License AGPL-3 - See http://www.gnu.org/licenses/agpl-3.0.html


def l10n_br_stock_unit_cost(line, taxes, price_unit, quantity, currency, partner):
    """Unit cost of goods bought by a Brazilian company, in ``currency``.

    ``line`` is a purchase order line or a vendor bill line (both carry the
    fiscal fields). The cost is the value of the goods, less the taxes
    included in the price that the company recovers (account tax with an
    account on its tax line: ICMS, PIS, COFINS), plus the taxes charged on
    top that it does not recover (account tax without account: IPI of a
    reseller), plus freight, insurance and other costs of the line. It is
    what the bill books on the stock input account.
    """
    result = taxes.compute_all(
        price_unit,
        currency=currency,
        quantity=quantity,
        product=line.product_id,
        partner=partner,
        rounding_method="round_globally",
        fiscal_taxes=line.fiscal_tax_ids,
        operation_line=line.fiscal_operation_line_id,
        cfop=line.cfop_id or None,
        ncm=line.ncm_id,
        nbs=line.nbs_id,
        nbm=line.nbm_id,
        cest=line.cest_id,
        discount_value=line.discount_value,
        insurance_value=line.insurance_value,
        other_value=line.other_value,
        ii_customhouse_charges=line.ii_customhouse_charges,
        freight_value=line.freight_value,
        fiscal_price=line.fiscal_price,
        fiscal_quantity=line.fiscal_quantity,
        uot_id=line.uot_id,
        icms_origin=line.icms_origin,
        ind_final=line.ind_final,
        ii_declared_value=line.ii_declared_value,
    )
    if line.cfop_id.code and line.cfop_id.code[:1] == "3":
        # Import entry: every tax is paid on top of the supplier price, so the
        # cost is the total of the entry (goods, freight, insurance, customs
        # expenses and taxes) less the taxes the company recovers (account tax
        # with an account). Same amount as the goods item of the bill plus its
        # taxes without account (_fiscal_unsigned_amount_currency).
        recovered = sum(
            tax["amount"]
            for tax in result["taxes"]
            if not tax.get("deductible")
            and not tax.get("tax_withholding")
            and tax.get("account_id")
        )
        total = line.fiscal_amount_total + line.amount_tax_withholding
        return (total - recovered) / quantity
    cost = result["total_excluded"]
    for tax in result["taxes"]:
        if tax.get("deductible"):
            continue
        recoverable = bool(tax.get("account_id"))
        if tax.get("tax_include") and recoverable:
            cost -= tax["amount"]
        elif not tax.get("tax_include") and not recoverable:
            cost += tax["amount"]
    cost += (
        (line.freight_value or 0.0)
        + (line.insurance_value or 0.0)
        + (line.other_value or 0.0)
    )
    return cost / quantity
