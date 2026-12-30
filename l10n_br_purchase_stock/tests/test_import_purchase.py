# Copyright 2026 TECPORT
# License AGPL-3 - See http://www.gnu.org/licenses/agpl-3.0.html
"""Import purchase with the real figures of a TECPORT process (RAM, invoice
CI-0011685, DUIMP 26BR0001792400-7, NF 3983), from the order to the bill, and
the domestic purchase already validated in TEST, that must not change."""

from odoo import Command
from odoo.exceptions import UserError, ValidationError
from odoo.tests import Form, tagged

from odoo.addons.l10n_br_account.tests.common import AccountMoveBRCommon


@tagged("post_install", "-at_install", "tecport_isolation", "tecport_import")
class TestImportPurchase(AccountMoveBRCommon):
    chart_template = "generic_coa"

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.company_data["company"]
        cls.brl = cls.env.ref("base.BRL")
        cls.usd = cls.env.ref("base.USD")
        cls.usd.active = True
        cls.env["account.chart.template"].load_fiscal_taxes(companies=[cls.company])
        cls.configure_normal_company_taxes()
        # the helper gives the company PIS 0.65% and COFINS 3%
        for definition, tax in (
            (cls.pis_tax_definition_empresa_lc, "tax_pis_1_65"),
            (cls.cofins_tax_definition_empresa_lc, "tax_cofins_7_6"),
        ):
            definition.tax_id = cls.env.ref(f"l10n_br_fiscal.{tax}")
        cls.company.write(
            {
                "tax_framework": "3",
                "profit_calculation": "real",
                "piscofins_id": cls.env.ref(
                    "l10n_br_fiscal.tax_pis_cofins_nao_columativo"
                ).id,
                "state_id": cls.env.ref("base.state_br_sp").id,
                "icms_regulation_id": cls.env.ref(
                    "l10n_br_fiscal.tax_icms_regulation"
                ).id,
                "delivery_costs": "line",
                "document_type_id": cls.env.ref("l10n_br_fiscal.document_55").id,
                "anglo_saxon_accounting": True,
            }
        )
        cls.env["ir.config_parameter"].sudo().set_param(
            "l10n_br_fiscal.ibs_cbs_informative", "True"
        )
        cls.operation = cls.env.ref("l10n_br_fiscal.fo_compras")
        cls.operation.with_company(cls.company).deductible_taxes = False
        cls.operation_line = cls.env.ref(
            "l10n_br_fiscal.fo_compras_compras_comercializacao"
        )
        # The Brazilian journals have no LATAM documents (the fiscal document of
        # the localization is used); a new test company may get them.
        if "l10n_latam_use_documents" in cls.env["account.journal"]:
            cls.env["account.journal"].search(
                [("company_id", "=", cls.company.id)]
            ).l10n_latam_use_documents = False
        cls._configure_account_taxes()
        cls._configure_stock()
        cls._configure_partners()

    @classmethod
    def _account(cls, name, code, account_type):
        return cls.env["account.account"].create(
            {
                "name": name,
                "code": code,
                "account_type": account_type,
                "company_ids": [Command.set(cls.company.ids)],
            }
        )

    @classmethod
    def _configure_account_taxes(cls):
        """Purchase taxes as TECPORT has them: ICMS, PIS and COFINS recovered,
        IPI and II without account (cost); and the import IPI, recovered."""
        cls.recover = {
            domain: cls._account(f"{domain} a recuperar", f"9918{i}", "asset_current")
            for i, domain in enumerate(("icms", "pis", "cofins", "ipi"))
        }
        groups = cls.env["account.tax.group"].search(
            [
                ("company_id", "=", cls.company.id),
                ("fiscal_tax_group_id", "!=", False),
            ]
        )
        cls.taxes = {}
        for domain in ("icms", "pis", "cofins", "ipi"):
            group = groups.filtered(
                lambda g, domain=domain: g.fiscal_tax_group_id.tax_domain == domain
            )[:1]
            taxes = cls.env["account.tax"].search(
                [("tax_group_id", "=", group.id), ("type_tax_use", "=", "purchase")]
            )
            tax = taxes[:1]
            (taxes - tax).active = False
            account = domain != "ipi" and cls.recover[domain]
            tax.write(cls._tax_values(account))
            cls.taxes[domain] = tax
            if domain == "ipi":
                cls.ipi_import = tax.copy(
                    {
                        "name": "IPI Importacao TESTE",
                        "l10n_br_import_only": True,
                        **cls._tax_values(cls.recover["ipi"]),
                    }
                )

    @classmethod
    def _tax_values(cls, account):
        lines = [
            Command.clear(),
            Command.create({"repartition_type": "base"}),
            Command.create(
                {"repartition_type": "tax", "account_id": account and account.id}
            ),
        ]
        return {
            "deductible": False,
            "invoice_repartition_line_ids": lines,
            "refund_repartition_line_ids": lines,
        }

    @classmethod
    def _configure_stock(cls):
        cls.stock = cls._account("Estoque", "99229", "asset_current")
        cls.transit = cls._account("Mercadoria em transito", "99250", "asset_current")
        cls.cogs = cls._account("CMV", "99139", "expense_direct_cost")
        cls.category = cls.env["product.category"].create({"name": "TECPORT TESTE"})
        cls.category.with_company(cls.company).write(
            {
                "property_cost_method": "fifo",
                "property_valuation": "real_time",
                "property_stock_valuation_account_id": cls.stock.id,
                "property_stock_account_input_categ_id": cls.transit.id,
                "property_stock_account_output_categ_id": cls.cogs.id,
                "property_account_expense_categ_id": cls.cogs.id,
                "property_stock_journal": cls.env["account.journal"]
                .create(
                    {
                        "name": "Estoque teste",
                        "code": "ESTT",
                        "type": "general",
                        "company_id": cls.company.id,
                    }
                )
                .id,
            }
        )
        cls.actuator = cls._product("TEST-2H03-00011", "8530.80.90")
        cls.seal_kit = cls._product("TEST-2H10-00101", "8484.90.00")
        # rates of the declaration, whatever the tables of the database hold
        cls.actuator.ncm_id.write(
            {
                "tax_ii_id": cls._fiscal_tax("ii", 12.6).id,
                "tax_ipi_id": cls._fiscal_tax("ipi", 6.5).id,
            }
        )
        cls.seal_kit.ncm_id.write(
            {
                "tax_ii_id": cls._fiscal_tax("ii", 16).id,
                "tax_ipi_id": cls._fiscal_tax("ipi", 7.8).id,
            }
        )

    @classmethod
    def _fiscal_tax(cls, domain, percent):
        taxes = cls.env["l10n_br_fiscal.tax"].search(
            [("tax_domain", "=", domain), ("percent_reduction", "=", 0)]
        )
        return taxes.filtered(lambda t: abs(t.percent_amount - percent) < 0.001)[:1]

    @classmethod
    def _ncm(cls, code):
        """The NCM table is trimmed in databases with demo data: the code is
        created when the database does not have it."""
        # sudo: only the fiscal data maintenance group creates NCMs
        ncm_model = cls.env["l10n_br_fiscal.ncm"].sudo()
        ncm = ncm_model.search([("code", "=", code)], limit=1) or ncm_model.create(
            {"code": code, "name": f"NCM {code} TEST"}
        )
        return ncm.sudo(False)

    @classmethod
    def _product(cls, code, ncm):
        product = cls.env["product.product"].create(
            {
                "name": code,
                "default_code": code,
                "is_storable": True,
                "categ_id": cls.category.id,
                "ncm_id": cls._ncm(ncm).id,
                "purchase_method": "receive",
            }
        )
        product.with_company(cls.company).write(
            {"fiscal_type": "00", "icms_origin": "1"}
        )
        return product

    @classmethod
    def _configure_partners(cls):
        ref = cls.env.ref
        Definition = cls.env["l10n_br_fiscal.tax.definition"]
        cls.profile = cls.env["l10n_br_fiscal.partner.profile"].create(
            {
                "code": "FEXTT",
                "name": "Fornecedor Exterior TESTE",
                "is_company": True,
                "default": False,
                "ind_ie_dest": "9",
                "tax_framework": "3",
            }
        )
        for tax, ncms in (
            ("tax_pis_importacao_2_10", False),
            ("tax_cofins_importacao_9_65", False),
            ("tax_icms_18", False),
            ("tax_cofins_importacao_10_25", cls.seal_kit.ncm_id),
        ):
            tax = ref(f"l10n_br_fiscal.{tax}")
            Definition.create(
                {
                    "fiscal_profile_id": cls.profile.id,
                    "tax_group_id": tax.tax_group_id.id,
                    "custom_tax": True,
                    "is_taxed": True,
                    "tax_id": tax.id,
                    "cst_id": tax.cst_in_id.id,
                    "ncm_ids": [Command.set(ncms.ids if ncms else [])],
                }
            )
        cls.foreign_vendor = cls.env["res.partner"].create(
            {
                "name": "Import vendor UK",
                "is_company": True,
                "country_id": ref("base.uk").id,
            }
        )
        cls.foreign_vendor.with_company(cls.company).fiscal_profile_id = cls.profile
        cls.domestic_vendor = cls.env["res.partner"].create(
            {
                "name": "Domestic vendor SP",
                "is_company": True,
                "country_id": ref("base.br").id,
                "state_id": ref("base.state_br_sp").id,
            }
        )
        cls.domestic_vendor.with_company(cls.company).fiscal_profile_id = ref(
            "l10n_br_fiscal.partner_fiscal_profile_cnt"
        )

    def _order(self, partner, lines, currency=None):
        order = (
            self.env["purchase.order"]
            .with_company(self.company)
            .create(
                {
                    "partner_id": partner.id,
                    "company_id": self.company.id,
                    "currency_id": (currency or self.brl).id,
                    "fiscal_operation_id": self.operation.id,
                    "order_line": [
                        Command.create(
                            {
                                "product_id": values.pop("product").id,
                                "fiscal_operation_id": self.operation.id,
                                "fiscal_operation_line_id": self.operation_line.id,
                                **values,
                            }
                        )
                        for values in lines
                    ],
                }
            )
        )
        order._compute_fiscal_amount()
        for line in order.order_line:
            line._onchange_fiscal_tax_ids()
        return order

    def _ram_order(self, currency=None, rate=1.0):
        return self._order(
            self.foreign_vendor,
            [
                {
                    "product": self.actuator,
                    "product_qty": 6,
                    "price_unit": 14853.60 / rate,
                    "freight_value": 9460.49 / rate,
                    "ii_customhouse_charges": 180.74 / rate,
                },
                {
                    "product": self.seal_kit,
                    "product_qty": 4,
                    "price_unit": 1639.8775 / rate,
                    "freight_value": 11.92 / rate,
                    "ii_customhouse_charges": 12.05 / rate,
                },
            ],
            currency,
        )

    def _receive(self, order):
        # TECPORT database: every line needs a lead time ("Plazo") to confirm
        for name, field in order.order_line._fields.items():
            if (
                (field.string or "").startswith("Plazo")
                and field.store
                and not field.readonly
                and field.type in ("char", "integer", "float")
            ):
                order.order_line[name] = "7" if field.type == "char" else 7
        try:
            order.button_confirm()
        except UserError as error:
            if "lead time" in str(error):
                self.skipTest("lead time required by another module")
            raise
        picking = order.picking_ids
        picking.move_ids.quantity = 0
        for move in picking.move_ids:
            move.quantity = move.product_uom_qty
            move.picked = True
        picking.with_context(skip_backorder=True).button_validate()
        self.assertEqual(picking.state, "done")
        return picking

    def _layer_value(self, order, product):
        moves = order.order_line.move_ids.filtered(lambda m: m.product_id == product)
        return sum(moves.stock_valuation_layer_ids.mapped("value"))

    def test_import_taxes_of_the_declaration(self):
        order = self._ram_order()
        actuator, kit = order.order_line
        self.assertEqual(actuator.cfop_id.code, "3102")
        expected = {
            actuator: {
                "ii_base": 98582.09,
                "ii_value": 12421.34,
                "ipi_value": 7215.22,
                "pis_value": 2070.22,
                "cofins_value": 9513.17,
                "icms_value": 28532.81,
            },
            kit: {
                "ii_base": 6571.43,
                "ii_value": 1051.43,
                "ipi_value": 594.58,
                "pis_value": 138.00,
                "cofins_value": 673.57,
                "icms_value": 1984.62,
            },
        }
        for line, values in expected.items():
            for field, value in values.items():
                self.assertAlmostEqual(
                    line[field], value, delta=0.011, msg=f"{line.name} {field}"
                )
        # NF 3983
        self.assertAlmostEqual(order.amount_total, 169541.27, delta=0.05)

    def test_import_receipt_cost_and_ipi_recovered(self):
        order = self._ram_order()
        for line in order.order_line:
            self.assertIn(self.ipi_import, line.taxes_id)
            self.assertNotIn(self.taxes["ipi"], line.taxes_id)
        self._receive(order)
        self.assertAlmostEqual(
            self._layer_value(order, self.actuator), 111184.17, delta=0.1
        )
        self.assertAlmostEqual(
            self._layer_value(order, self.seal_kit), 7634.91, delta=0.1
        )

    def test_import_order_in_dollars(self):
        rate = 5.1575
        self.env["res.currency.rate"].search(
            [("currency_id", "=", self.usd.id), ("company_id", "=", self.company.id)]
        ).unlink()
        self.env["res.currency.rate"].create(
            {
                "name": "2026-01-01",
                "currency_id": self.usd.id,
                "company_id": self.company.id,
                "inverse_company_rate": rate,
            }
        )
        order = self._ram_order(self.usd, rate)
        self.assertAlmostEqual(order.l10n_br_exchange_rate, rate, places=5)
        self._receive(order)
        self.assertAlmostEqual(
            self._layer_value(order, self.actuator), 111184.17, delta=1.0
        )
        self.assertAlmostEqual(
            self._layer_value(order, self.seal_kit), 7634.91, delta=1.0
        )

    def _bill(self, order, number="3983"):
        order.action_create_invoice()
        bill = order.invoice_ids
        # what the user fills in on the screen
        bill.write(
            {
                "invoice_date": bill.date,
                "issuer": "partner",
                "document_serie": "1",
                "document_number": number,
            }
        )
        return bill

    def _balance(self, bill, account):
        return sum(
            bill.line_ids.filtered(lambda line: line.account_id == account).mapped(
                "balance"
            )
        )

    def test_import_bill_clears_the_transit_account(self):
        order = self._ram_order()
        self._receive(order)
        bill = self._bill(order)
        self.assertAlmostEqual(sum(bill.line_ids.mapped("balance")), 0.0, places=2)
        self.assertAlmostEqual(self._balance(bill, self.transit), 118819.08, delta=0.1)
        for domain, value in (
            ("icms", 30517.43),
            ("pis", 2208.22),
            ("cofins", 10186.74),
            ("ipi", 7809.80),
        ):
            self.assertAlmostEqual(
                self._balance(bill, self.recover[domain]), value, delta=0.02, msg=domain
            )
        self.assertAlmostEqual(bill.amount_total, 169541.27, delta=0.05)

    def test_import_bill_posted_without_price_difference(self):
        """As in TEST: the II account tax is deductible (not on the lines), so
        the Import Tax stays in the goods item; posting changes no cost."""
        self.env["account.tax"].search(
            [
                ("company_id", "=", self.company.id),
                ("tax_group_id.fiscal_tax_group_id.tax_domain", "=", "ii"),
            ]
        ).deductible = True
        order = self._ram_order()
        self._receive(order)
        bill = self._bill(order)
        self.assertFalse(
            bill.line_ids.tax_line_id.filtered(
                lambda t: t.tax_group_id.fiscal_tax_group_id.tax_domain == "ii"
            )
        )
        self.assertAlmostEqual(self._balance(bill, self.transit), 118819.08, delta=0.1)
        bill.action_post()
        self.assertEqual(bill.state, "posted")
        self.assertAlmostEqual(
            self._layer_value(order, self.actuator), 111184.17, delta=0.1
        )
        self.assertAlmostEqual(
            self._layer_value(order, self.seal_kit), 7634.91, delta=0.1
        )
        self.assertEqual(len(order.order_line.move_ids.stock_valuation_layer_ids), 2)

    def test_import_bill_leaves_only_the_goods_to_the_supplier(self):
        """RAM: note of 169,541.28, of which 95,681.11 is owed to the supplier;
        taxes, Siscomex and freight are written off against the advances."""
        advance = self._account("Adiantamentos p/ importacao", "99167", "asset_current")
        usd = self.env.ref("base.USD")
        usd.active = True
        self.env["res.currency.rate"].create(
            {
                "currency_id": usd.id,
                "company_id": self.company.id,
                "name": "2020-09-21",
                "inverse_company_rate": 5.1575,
            }
        )

        def new_bill(number):
            order = self._ram_order(currency=usd, rate=5.1575)
            self._receive(order)
            return self._bill(order, number)

        # no account set: nothing changes
        bill = new_bill("3983")
        bill.action_post()
        self.assertFalse(bill.l10n_br_import_advance_move_id)
        self.assertAlmostEqual(bill.amount_residual, bill.amount_total, places=2)

        self.company.l10n_br_import_advance_account_id = advance
        bill = new_bill("3984")
        before = {line: line.balance for line in bill.line_ids}
        bill.action_post()
        entry = bill.l10n_br_import_advance_move_id
        self.assertEqual(entry.state, "posted")
        self.assertAlmostEqual(bill.amount_residual, 18551.84, delta=0.02)
        self.assertAlmostEqual(-bill.amount_residual_signed, 95681.11, delta=0.1)
        credit = -self._balance(entry, advance)
        self.assertAlmostEqual(credit, 169541.28 - 95681.11, delta=0.1)
        self.assertAlmostEqual(sum(entry.line_ids.mapped("balance")), 0.0, places=2)
        # the bill itself and the cost are the same
        for line, balance in before.items():
            self.assertAlmostEqual(line.balance, balance, places=2)
        self.assertAlmostEqual(self._balance(bill, self.transit), 118819.08, delta=0.1)

        # back to draft, the entry is cancelled; posted again, a new one
        bill.button_draft()
        self.assertEqual(entry.state, "cancel")
        self.assertFalse(bill.l10n_br_import_advance_move_id)
        bill.action_post()
        self.assertTrue(bill.l10n_br_import_advance_move_id)
        self.assertNotEqual(bill.l10n_br_import_advance_move_id, entry)
        self.assertAlmostEqual(bill.amount_residual, 18551.84, delta=0.02)

        # installments: each one keeps its share of the goods
        bill = new_bill("3985")
        bill.invoice_payment_term_id = self.env["account.payment.term"].create(
            {
                "name": "50/50",
                "line_ids": [
                    Command.create(
                        {"value": "percent", "value_amount": 50, "nb_days": days}
                    )
                    for days in (30, 60)
                ],
            }
        )
        bill.action_post()
        residuals = bill.line_ids.filtered(
            lambda line: line.display_type == "payment_term"
        ).mapped("amount_residual_currency")
        self.assertEqual(len(residuals), 2)
        for residual in residuals:
            self.assertAlmostEqual(-residual, 9275.92, delta=0.05)

    def test_domestic_bill_has_no_import_advance(self):
        self.company.l10n_br_import_advance_account_id = self._account(
            "Adiantamentos p/ importacao", "99167", "asset_current"
        )
        order = self._order(
            self.domestic_vendor,
            [{"product": self.actuator, "product_qty": 10, "price_unit": 100}],
        )
        self._receive(order)
        bill = self._bill(order)
        bill.action_post()
        self.assertFalse(bill.l10n_br_import_advance_move_id)
        self.assertAlmostEqual(bill.amount_residual, bill.amount_total, places=2)

    def test_order_form_shows_rate_and_line_freight(self):
        arch = self.env["purchase.order"].get_view(
            self.env.ref("purchase.purchase_order_form").id, "form"
        )["arch"]
        self.assertIn('name="l10n_br_exchange_rate"', arch)
        self.assertIn('name="freight_value"', arch)

    def test_domestic_purchase_unchanged(self):
        """TVH purchase validated in TEST on 2026-12-24: 10 x R$ 100."""
        self.actuator.ncm_id.tax_ipi_id = self._fiscal_tax("ipi", 3.25)
        order = self._order(
            self.domestic_vendor,
            [{"product": self.actuator, "product_qty": 10, "price_unit": 100.0}],
        )
        line = order.order_line
        self.assertEqual(line.cfop_id.code, "1102")
        self.assertIn(self.taxes["ipi"], line.taxes_id)
        self.assertNotIn(self.ipi_import, line.taxes_id)
        self.assertAlmostEqual(order.amount_total, 1032.50, places=2)
        self.assertFalse(order.l10n_br_exchange_rate)
        self._receive(order)
        self.assertAlmostEqual(self._layer_value(order, self.actuator), 760.0, places=2)
        bill = self._bill(order)
        self.assertAlmostEqual(self._balance(bill, self.transit), 760.0, places=2)
        self.assertAlmostEqual(self._balance(bill, self.recover["icms"]), 180.0, 2)
        self.assertAlmostEqual(self._balance(bill, self.recover["pis"]), 16.5, 2)
        self.assertAlmostEqual(self._balance(bill, self.recover["cofins"]), 76.0, 2)
        self.assertAlmostEqual(bill.amount_total, 1032.50, places=2)
        bill.action_post()
        self.assertAlmostEqual(self._layer_value(order, self.actuator), 760.0, places=2)

    def test_service_invoice_with_iss(self):
        """NFS-e 143 of TECPORT: R$ 16,780.00, ISS 5% 839.00, PIS 276.87 and
        COFINS 1,275.28, each one taken out of the revenue and payable. The
        deductible taxes (-100%) are created as the user does on the screen."""
        ref = self.env.ref
        operation = ref("l10n_br_fiscal.fo_venda")
        operation.with_company(self.company).deductible_taxes = True
        self.company.tax_issqn_id = ref("l10n_br_fiscal.tax_issqn_5")
        self.company._onchange_tax_issqn_id()
        accounts = {}
        for number, (domain, name) in enumerate(
            (
                ("issqn", "tax_issqn_5"),
                ("pis", "tax_pis_1_65"),
                ("cofins", "tax_cofins_7_6"),
            )
        ):
            taxes = (
                ref(f"l10n_br_fiscal.{name}")
                ._account_taxes(self.company)
                .filtered(lambda t: t.type_tax_use == "sale")
            )
            payable = self._account(
                f"{domain} a recolher", f"9891{number}", "liability_current"
            )
            deduction = self._account(f"{domain} deducao", f"9812{number}", "income")
            normal = taxes.filtered(lambda t: not t.deductible)[:1]
            (taxes - normal).active = False
            normal.write(self._tax_values(payable))
            lines = [
                Command.clear(),
                Command.create({"repartition_type": "base"}),
                Command.create(
                    {
                        "repartition_type": "tax",
                        "factor_percent": -100,
                        "account_id": deduction.id,
                    }
                ),
            ]
            values = {
                "invoice_repartition_line_ids": lines,
                "refund_repartition_line_ids": lines,
            }
            deductible = normal.copy(
                {"name": f"{domain} dedutivel", "deductible": True, **values}
            )
            deductible.copy({"name": f"{domain} copia"}).active = False
            with self.assertRaises(ValidationError), self.cr.savepoint():
                normal.write(values)
            with self.assertRaises(ValidationError), self.cr.savepoint():
                deductible.deductible = False
            accounts[domain] = (payable, deduction)
        service = self.env["product.product"].create(
            {
                "name": "Servico de manutencao",
                "type": "service",
                "fiscal_type": "09",
                "tax_icms_or_issqn": "issqn",
                "service_type_id": ref("l10n_br_fiscal.service_type_1401").id,
                "ncm_id": ref("l10n_br_fiscal.ncm_00000000").id,
                "taxes_id": [Command.clear()],
            }
        )
        serie = self.env["l10n_br_fiscal.document.serie"].create(
            {
                "code": "77",
                "name": "Serie servico",
                "document_type_id": ref("l10n_br_fiscal.document_SE").id,
                "company_id": self.company.id,
            }
        )
        # mblz_cl_in_invoice_report reads the toolbar, that Form does not ask for
        Move = type(self.env["account.move"])
        original = Move.get_views

        def get_views(model, views, options=None):
            return original(model, views, dict(options or {}, toolbar=True))

        self.patch(Move, "get_views", get_views)
        with Form(
            self.env["account.move"]
            .with_company(self.company)
            .with_context(default_move_type="out_invoice")
        ) as form:
            form.partner_id = self.domestic_vendor
            form.document_type_id = ref("l10n_br_fiscal.document_SE")
            form.fiscal_operation_id = operation
            form.document_serie_id = serie
            with form.invoice_line_ids.new() as line:
                line.product_id = service
                line.price_unit = 16780
        invoice = form.record
        self.assertAlmostEqual(invoice.amount_total, 16780.00, places=2)
        for domain, value in (
            ("issqn", 839.00),
            ("pis", 276.87),
            ("cofins", 1275.28),
        ):
            payable, deduction = accounts[domain]
            self.assertAlmostEqual(
                self._balance(invoice, payable), -value, places=2, msg=domain
            )
            self.assertAlmostEqual(
                self._balance(invoice, deduction), value, places=2, msg=domain
            )
        income = invoice.line_ids.filtered(lambda x: x.display_type == "product")
        self.assertAlmostEqual(sum(income.mapped("balance")), -16780.00, places=2)
