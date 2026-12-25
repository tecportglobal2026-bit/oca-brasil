# Copyright 2026 TECPORT
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).
from odoo import models

from ..list_columns import is_br_main_company

# registers that Odoo opens as cards. Boards that work by cards (CRM pipeline,
# projects, dashboards) are not here on purpose.
LIST_FIRST_MODELS = {"res.partner", "product.template", "product.product"}


class IrActionsActWindow(models.Model):
    _inherit = "ir.actions.act_window"

    def _get_action_dict(self):
        """TECPORT: list instead of cards when the main company is Brazilian.

        Nothing is written on the action, which all the companies share.
        """
        result = super()._get_action_dict()
        views = result.get("views") or []
        modes = [mode for _view_id, mode in views]
        if (
            result.get("res_model") in LIST_FIRST_MODELS
            and modes[:1] == ["kanban"]
            and "list" in modes
            and is_br_main_company(self.env)
        ):
            result["views"] = sorted(views, key=lambda view: view[1] != "list")
            result["view_mode"] = ",".join(mode for _id, mode in result["views"])
        return result
