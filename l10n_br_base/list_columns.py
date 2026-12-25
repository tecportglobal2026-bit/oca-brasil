# Copyright 2026 TECPORT
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).
"""TECPORT: default columns of the lists when the main company is Brazilian.

Only the default changes ("optional"): each user still picks other columns,
and that choice, kept by the browser, wins over the default.
"""
from lxml import etree


def is_br_main_company(env):
    return env.company.country_id.code == "BR"


def set_default_columns(arch, shown, fixed_to_hide=()):
    """Show by default only the columns ``shown`` among the optional ones.

    :param fixed_to_hide: columns that have no "optional" and become optional
    """
    for node in arch.xpath("./field"):
        name = node.get("name")
        if node.get("column_invisible") in ("1", "True"):
            continue
        if node.get("optional"):
            node.set("optional", "show" if name in shown else "hide")
        elif name in fixed_to_hide:
            node.set("optional", "hide")


def highlight_company(arch, show):
    """Company of each order in color: orange (head office) or blue (branch).

    :param show: displayed by default, when more than one company is selected
    """
    for node in arch.xpath("./field[@name='company_id']"):
        if node.get("column_invisible") in ("1", "True"):
            continue
        node.set("widget", "badge")
        node.set("readonly", "1")
        node.set("class", "o_l10n_br_company")
        node.set("decoration-warning", "not l10n_br_is_branch")
        node.set("decoration-info", "l10n_br_is_branch")
        node.set("optional", "show" if show else "hide")
        node.addprevious(
            etree.Element("field", name="l10n_br_is_branch", column_invisible="1")
        )
