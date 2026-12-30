# Copyright 2026 TECPORT
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).
"""TECPORT databases have product_unique_code, that requires a unique code in
every product. The products created by the test classes of Odoo have no code.
"""
from uuid import uuid4

from odoo import api
from odoo.modules.registry import Registry
from odoo.tests.common import get_db_name


class ProductCodeMixin:
    """Put it before the Odoo test class: gives a code to products without one,
    only while the test class runs."""

    @classmethod
    def setUpClass(cls):
        registry = Registry(get_db_name())
        for model in ("product.template", "product.product"):
            cls._fill_product_code(registry[model])
        super().setUpClass()

    @classmethod
    def _fill_product_code(cls, model_class):
        original = model_class.create

        @api.model_create_multi
        def create(self, vals_list):
            # The template of a product.product takes the code of the product
            if not (
                self._name == "product.template"
                and self.env.context.get("default_codes")
            ):
                vals_list = [
                    vals
                    if vals.get("default_code")
                    else dict(vals, default_code=f"TEST-{uuid4().hex[:10]}")
                    for vals in vals_list
                ]
            return original(self, vals_list)

        cls.classPatch(model_class, "create", create)
