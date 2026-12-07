# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

from odoo import fields, models


class BaseDocumentLayout(models.TransientModel):
    """The layout preview renders the external layouts with this wizard as
    ``company``, so it needs what the inherited layouts read from the company."""

    _inherit = "base.document.layout"

    report_tax_framework = fields.Boolean(
        related="company_id.report_tax_framework",
    )

    def _get_report_option(self, option):
        self.ensure_one()
        return self.company_id._get_report_option(option)
