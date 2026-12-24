# Copyright 2026 TECPORT
# License AGPL-3 - See http://www.gnu.org/licenses/agpl-3.0.html
"""Single criterion for applying Brazilian-only logic (TECPORT isolation).

Brazilian logic must run only for documents owned by a company whose
fiscal country is Brazil. It must NOT depend on:
- the user's active company (self.env.company),
- the user's / partner's country,
- the presence of a Brazilian field or fiscal operation,
- module installation or load order.
"""


def is_br_company(company):
    """True when ``company`` is fiscally Brazilian."""
    if not company:
        return False
    company = company[:1]
    # The fiscal country decides; the company's own country also counts so a
    # Brazilian company whose generic chart left another fiscal country (as
    # the OCA test companies do) is still treated as Brazilian. A Peruvian,
    # Chilean, US or Chinese company matches neither.
    return "BR" in (
        company.account_fiscal_country_id.code,
        company.country_id.code,
    )


def has_br_company(companies):
    """True when at least one of the selected ``companies`` is Brazilian."""
    return any(is_br_company(company) for company in companies)


def is_br_record(record):
    """True when the document owning ``record`` belongs to a BR company.

    Works for account.move(.line), sale.order(.line), purchase.order(.line)
    and any record exposing ``company_id``. Records without company are
    never considered Brazilian.
    """
    if not record:
        return False
    company = record[:1].company_id if "company_id" in record._fields else None
    return is_br_company(company)


def split_br(records):
    """Split a recordset into (brazilian, others) by owning company."""
    br = records.filtered(is_br_record)
    return br, records - br
