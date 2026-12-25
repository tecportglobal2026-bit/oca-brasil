# Copyright 2026 TECPORT
# License AGPL-3 - See http://www.gnu.org/licenses/agpl-3.0.html
"""Lock the fiscal fields of a form for who is not in the fiscal team.

The user picks the operation, the goods, the quantity and the price. The line
of the operation, the CFOP, the taxes and the consumer indicator come from the
registers and are shown, but only the fiscal team changes them.
"""

FISCAL_GROUP = "l10n_br_fiscal.group_user"

# commercial data of the line: whoever sells fills it in
COMMERCIAL_FIELDS = {
    "company_id",
    "currency_id",
    "discount_value",
    "fiscal_operation_id",
    "freight_value",
    "insurance_value",
    "manual_additional_data",
    "name",
    "other_value",
    "partner_id",
    "partner_order",
    "partner_order_line",
    "price_unit",
    "product_id",
    "quantity",
    "uom_id",
}


def _lock(node, condition, force_save=True):
    current = node.get("readonly")
    if current in ("1", "True", "true"):
        return
    node.set("readonly", f"({current}) or ({condition})" if current else condition)
    if force_save:
        # the values set by the onchanges must reach the server
        node.set("force_save", "1")


def lock_fiscal_fields(
    arch, env, line_paths, line_condition, header_fields, header_condition
):
    """Make the fiscal fields of ``arch`` readonly when the conditions hold.

    The conditions name the owning company, so the documents of the other
    countries are never affected.
    """
    names = set(env["l10n_br_fiscal.document.line.mixin"]._fields) - COMMERCIAL_FIELDS
    for path in line_paths:
        for node in arch.xpath(f"{path}//field"):
            if len(node.xpath("ancestor::field")) != 1:
                continue
            if node.get("name") in ("tax_id", "tax_ids"):
                _lock(node, line_condition, force_save=False)
            elif node.get("name") in names:
                _lock(node, line_condition)
    for name in header_fields:
        for node in arch.xpath(f"//field[@name='{name}'][not(ancestor::field)]"):
            _lock(node, header_condition)
