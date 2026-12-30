# Copyright 2026 TECPORT
# License AGPL-3 - See http://www.gnu.org/licenses/agpl-3.0.html
from odoo.tests.common import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.addons.l10n_br_account.tests.product_code import ProductCodeMixin


@tagged("post_install", "-at_install", "tecport_isolation")
class TestPaymentMethodIsolation(ProductCodeMixin, AccountTestInvoicingCommon):
    country_code = "PE"

    def test_no_payment_method_in_foreign_companies(self):
        """The invoices of the other countries don't get 15 - Boleto."""
        for move_type in ("out_invoice", "in_invoice", "entry"):
            move = self.env["account.move"].create({"move_type": move_type})
            self.assertFalse(move.l10n_br_nfe_payment_method)
