# Copyright (C) 2009 Gabriel C. Stabel
# Copyright (C) 2009 Renato Lima (Akretion)
# Copyright (C) 2012 Raphaël Valyi (Akretion)
# License AGPL-3 - See http://www.gnu.org/licenses/agpl-3.0.html


import re
import unicodedata
from collections import defaultdict

from erpbrasil.base.fiscal import cnpj_cpf

from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.osv import expression

from ..list_columns import is_br_main_company, set_default_columns
from ..tools import check_cnpj_cpf, check_ie

# TECPORT: what comes after " - " may only tell the users which unit it is, as in
# "PORTO S/A - FILIAL 0002" or, after the legal form, "PORTO LTDA. - PORTO RJ".
# "LTDA - ME" and the like are part of the registered name.
UNIT_SUFFIX = re.compile(r"\s+-\s+(FILIAL|MATRIZ|UNIDADE)\b.*$", re.IGNORECASE)
AFTER_LEGAL_FORM = re.compile(
    r"^(.*?\b(?:LTDA|EIRELI|S\.?/?A)\.?)\s+-\s+(?!ME\b|EPP\b|EM\s).+$",
    re.IGNORECASE,
)
# registration data: whoever saves any of them leaves the legal name filled
LEGAL_NAME_TRIGGERS = {
    "name",
    "legal_name",
    "is_company",
    "country_id",
    "state_id",
    "city_id",
    "city",
    "street",
    "zip",
    "vat",
    "l10n_br_ie_code",
}


class Partner(models.Model):
    _name = "res.partner"
    _inherit = [_name, "l10n_br_base.party.mixin"]

    @property
    def _rec_names_search(self):
        names = super()._rec_names_search
        # not "names +=": that would extend the parent class attribute in place
        return names + ["cnpj_cpf_stripped", "legal_name", "l10n_br_ie_code"]

    @api.model
    def _l10n_br_has_br_company(self):
        """TECPORT isolation: is any of the selected companies Brazilian?"""
        return "BR" in self.env.companies.sudo().mapped("country_id.code")

    @api.model
    def _get_view_cache_key(self, view_id=None, view_type="form", **options):
        key = super()._get_view_cache_key(view_id, view_type, **options)
        if view_type in ("list", "kanban"):
            return key + (
                self._l10n_br_has_br_company(),
                is_br_main_company(self.env),
            )
        return key

    @api.model
    def _get_view(self, view_id=None, view_type="form", **options):
        """TECPORT isolation: no CNPJ/CPF on lists and cards without a BR company."""
        arch, view = super()._get_view(view_id, view_type, **options)
        if view_type == "list" and not self._l10n_br_has_br_company():
            for node in arch.xpath("//field[@name='vat_formatted_cnpj']"):
                node.set("column_invisible", "1")
        elif view_type == "list":
            # the column of Odoo has the document of the other countries too
            for node in arch.xpath("//field[@name='vat']"):
                node.set("string", "Documento (todos os países)")
        if (
            view_type == "list"
            and view == self.env.ref("base.view_partner_tree", raise_if_not_found=False)
            and is_br_main_company(self.env)
        ):
            set_default_columns(
                arch,
                {"vat_formatted_cnpj", "city", "state_id"},
                fixed_to_hide={"company_id"},
            )
        if view_type == "kanban" and not self._l10n_br_has_br_company():
            for node in arch.xpath("//field[@name='vat_formatted_cnpj']"):
                node.getparent().remove(node)
        return arch, view

    def _inverse_street_data(self):
        """In Brazil the address format is street_name, street_number
        (comma instead of space)"""
        br_partner_ids = self.filtered(lambda line: line._is_br_partner())
        not_br_partner = self - br_partner_ids
        for partner in br_partner_ids:
            street = (
                (partner.street_name or "") + ", " + (partner.street_number or "")
            ).strip()
            if partner.street_number2:
                street = street + " - " + partner.street_number2
            partner.street = street
        return super(Partner, not_br_partner)._inverse_street_data()

    l10n_br_rg_code = fields.Char(string="RG")

    pix_key_ids = fields.One2many(
        string="Pix Keys",
        comodel_name="res.partner.pix",
        inverse_name="partner_id",
        help="Keys for Brazilian instant payment (pix)",
    )

    is_br_partner = fields.Boolean(
        compute="_compute_br_partner",
        help="Is it a Brazilian partner?",
    )

    @api.returns("self", lambda value: value.id)
    def copy(self, default=None):
        if self.is_br_partner:
            if default is None:
                default = {}
            if "vat" not in default:
                # CNPJ should be unique:
                default["vat"] = None
        return super().copy(default)

    def _commercial_sync_from_company(self):
        """
        Overriden to avoid copying the CNPJ (vat field) to children companies
        """
        if not self.is_br_partner:
            return super()._commercial_sync_from_company()

        commercial_partner = self.commercial_partner_id
        if commercial_partner != self:
            sync_vals = commercial_partner._update_fields_values(
                [field for field in self._commercial_fields() if field != "vat"]
            )
            self.write(sync_vals)
            self._commercial_sync_to_children()

    def _commercial_sync_to_children(self, fields_to_sync=None):
        """
        Overriden to avoid copying the CNPJ (vat field) to parent partners
        """
        if not self.is_br_partner:
            return super()._commercial_sync_to_children(fields_to_sync)

        commercial_partner = self.commercial_partner_id
        sync_vals = commercial_partner._update_fields_values(
            [field for field in self._commercial_fields() if field != "vat"]
        )
        sync_children = self.child_ids.filtered(lambda c: not c.is_company)
        for child in sync_children:
            child._commercial_sync_to_children(fields_to_sync)
        res = sync_children.write(sync_vals)
        sync_children._compute_commercial_partner()
        return res

    @api.constrains("vat", "l10n_br_ie_code")
    def _check_cnpj_l10n_br_ie_code(self):
        if self.env.context.get("disable_allow_cnpj_multi_ie") or self.env.context.get(
            "allow_vat_duplicate"
        ):
            return

        # Skip an empty normalized document (e.g. `vat = "/"`, which `base`
        # documents as "not subject to tax" and which normalizes to an empty
        # string): the domains below would otherwise match every other partner
        # with an empty document.
        records = self.filtered(lambda r: r.vat and r.cnpj_cpf_stripped)
        if not records:
            return

        # allow_cnpj_multi_ie is a res.config.settings boolean: it is stored
        # as "True" when enabled and removed entirely when disabled
        # (set_param deletes on a False bool), so a plain bool() reads it
        # correctly (absent -> strict), matching base_setup.show_effect.
        allow_cnpj_multi_ie = bool(
            self.env["ir.config_parameter"]
            .sudo()
            .get_param("l10n_br_base.allow_cnpj_multi_ie")
        )

        # 18.0 stores `vat` unformatted (OCA/l10n-brazil#4671) and compares by
        # `vat` directly, so it is the key here; `cnpj_cpf_stripped` only
        # guards the empty document above.
        # One search for the records without parent; the others keep their
        # own search, whose domain also excludes the parent and its children.
        candidates_by_vat = defaultdict(list)
        vat_values = list(
            set(records.filtered(lambda r: not r.parent_id).mapped("vat"))
        )
        if vat_values:
            for candidate in self.env["res.partner"].search(
                [("vat", "in", vat_values)]
            ):
                candidates_by_vat[candidate.vat].append(candidate)

        for record in records:
            if record.parent_id:
                matches = record.env["res.partner"].search(
                    [
                        ("id", "not in", record.parent_id.ids),
                        ("parent_id", "not in", record.parent_id.ids),
                        ("vat", "=", record.vat),
                        ("id", "!=", record.id),
                        ("parent_id", "!=", record.id),
                    ]
                )
            else:
                # same filter as the domain above, in the search order
                matches = record.env["res.partner"].browse(
                    [
                        candidate.id
                        for candidate in candidates_by_vat[record.vat]
                        if candidate.id != record.id
                        and candidate.parent_id.id != record.id
                    ]
                )
            if matches:
                if cnpj_cpf.validar_cnpj(record.vat):
                    if allow_cnpj_multi_ie:
                        for partner in matches:
                            if (
                                partner.l10n_br_ie_code == record.l10n_br_ie_code
                                and record.l10n_br_ie_code
                            ):
                                raise ValidationError(
                                    self.env._(
                                        "There is already a partner %(name)s "
                                        "(ID %(partner_id)s) with this "
                                        "Estadual Inscription %(incr_est)s!",
                                        name=partner.name,
                                        partner_id=partner.id,
                                        incr_est=partner.l10n_br_ie_code,
                                    )
                                )
                    else:
                        raise ValidationError(
                            self.env._(
                                "There is already a partner %(name)s "
                                "(ID %(partner_id)s) with this CNPJ %(vat)s!",
                                name=matches[0].name,
                                partner_id=matches[0].id,
                                vat=record.vat,
                            )
                        )
                elif not record.is_company:
                    raise ValidationError(
                        self.env._(
                            "There is already a partner %(name)s (ID %(partner_id)s) "
                            "with this CPF/RG! %(vat)s",
                            name=matches[0].name,
                            partner_id=matches[0].id,
                            vat=matches[0].vat,
                        )
                    )

    def _l10n_br_needs_legal_name(self):
        """TECPORT: a company of a Brazilian register without legal name."""
        self.ensure_one()
        return (
            self.env.company.country_id.code == "BR"
            and self.is_company
            and self.country_id.code in ("BR", False)
            and bool((self.name or "").strip())
            and not (self.legal_name or "").strip()
        )

    @api.model
    def _l10n_br_legal_name_from(self, name):
        """The name, without what only tells the units of a company apart."""
        name = name.strip()
        name = UNIT_SUFFIX.sub("", name) or name
        return AFTER_LEGAL_FORM.sub(r"\1", name)

    def _l10n_br_fill_legal_name(self):
        """TECPORT: the legal name goes to the NF-e, so it is never blank."""
        for record in self:
            if record._l10n_br_needs_legal_name():
                record.legal_name = record._l10n_br_legal_name_from(record.name)

    @api.onchange("name", "is_company")
    def _onchange_l10n_br_legal_name(self):
        """Only fills a blank legal name: changing the name later keeps it."""
        self._l10n_br_fill_legal_name()

    @api.model_create_multi
    def create(self, vals_list):
        partners = super().create(vals_list)
        partners._l10n_br_fill_legal_name()
        return partners

    def write(self, vals):
        result = super().write(vals)
        if LEGAL_NAME_TRIGGERS.intersection(vals):
            self._l10n_br_fill_legal_name()
        return result

    @api.model
    def _l10n_br_normalize(self, text):
        """TECPORT: compare without accents, case, punctuation and spaces."""
        text = unicodedata.normalize("NFKD", text or "")
        return "".join(char for char in text if char.isalnum()).upper()

    def _l10n_br_same_place(self, other):
        """Same state and city; what is not informed cannot tell them apart."""
        self.ensure_one()
        if self.state_id and other.state_id and self.state_id != other.state_id:
            return False
        city, other_city = (
            self._l10n_br_normalize(p.city_id.name or p.city) for p in (self, other)
        )
        return not city or not other_city or city == other_city

    @api.constrains(
        "name", "city", "city_id", "state_id", "country_id", "is_company", "active"
    )
    def _check_l10n_br_same_name(self):
        """TECPORT: two companies cannot look the same to who picks them.

        The Name is what the user sees on the orders, so it is the Name that has
        to differ. The legal name stays as registered: it goes to the NF-e.
        Only for the Brazilian contacts edited in a Brazilian company.
        """
        if self.env.company.country_id.code != "BR":
            return
        for record in self:
            if (
                not record.active
                or not record.is_company
                or record.parent_id
                or record.country_id.code != "BR"
                or not (record.name or "").strip()
            ):
                continue
            key = self._l10n_br_normalize(record.name)
            candidates = self.search(
                [
                    ("id", "!=", record.id),
                    ("is_company", "=", True),
                    ("parent_id", "=", False),
                    ("country_id", "=", record.country_id.id),
                    ("name", "ilike", record.name.split()[0]),
                ]
            )
            for other in candidates:
                if self._l10n_br_normalize(
                    other.name
                ) == key and record._l10n_br_same_place(other):
                    raise ValidationError(
                        self.env._(
                            "Já existe a empresa %(name)s em %(city)s (CNPJ "
                            "%(vat)s).\n\nSe for a mesma, use o cadastro que já "
                            "existe. Se for outra unidade, diferencie no campo "
                            "Nome, por exemplo: %(name)s - FILIAL 0002. Não mude "
                            "a Razão Social, que sai na nota fiscal.",
                            name=other.name,
                            city=other.city_id.name
                            or other.city
                            or self.env._("cidade não informada"),
                            vat=other.vat or self.env._("não informado"),
                        )
                    )

    @api.constrains("vat", "country_id")
    def _check_cnpj_cpf(self):
        for record in self:
            check_cnpj_cpf(
                record.env,
                record.vat,
                record.country_id,
            )

    @api.constrains("l10n_br_ie_code", "state_id", "is_company")
    def _check_ie(self):
        """Checks if company register number in field insc_est is valid,
        this method call others methods because this validation is State wise

        :Return: True or False.
        """
        for record in self:
            if record.is_company:
                check_ie(
                    record.env,
                    record.l10n_br_ie_code,
                    record.state_id,
                    record.country_id,
                )

    @api.constrains("state_tax_number_ids")
    def _check_state_tax_number_ids(self):
        """Checks if field other insc_est is valid,
        this method call others methods because this validation is State wise
        :Return: True or False.
        """
        codes_by_state = defaultdict(set)
        for line in self.state_tax_number_ids:
            codes_by_state[line.state_id.id].add(line.l10n_br_ie_code)
        partner_ids_by_key = defaultdict(list)
        if codes_by_state:
            domain = expression.OR(
                [
                    [
                        ("state_id", "=", state_id),
                        ("l10n_br_ie_code", "in", list(codes)),
                    ]
                    for state_id, codes in codes_by_state.items()
                ]
            )
            for partner in self.env["res.partner"].search(domain):
                key = (partner.state_id.id, partner.l10n_br_ie_code)
                partner_ids_by_key[key].append(partner.id)

        for record in self:
            for l10n_br_ie_code_line in record.state_tax_number_ids:
                check_ie(
                    record.env,
                    l10n_br_ie_code_line.l10n_br_ie_code,
                    l10n_br_ie_code_line.state_id,
                    record.country_id,
                )

                if l10n_br_ie_code_line.state_id.id == record.state_id.id:
                    raise ValidationError(
                        self.env._(
                            "There can only be one state tax"
                            " number per state for each partner!"
                        )
                    )
                key = (
                    l10n_br_ie_code_line.state_id.id,
                    l10n_br_ie_code_line.l10n_br_ie_code,
                )
                duplicate_ie = self.env["res.partner"].browse(
                    [pid for pid in partner_ids_by_key[key] if pid != record.id]
                )
                if duplicate_ie:
                    raise ValidationError(
                        self.env._(
                            "State Tax Number already used %(name)s",
                            name=duplicate_ie.name,
                        )
                    )

    @api.model
    def _address_fields(self):
        """Returns the list of address
        fields that are synced from the parent."""
        return super()._address_fields() + ["district"]

    @api.onchange("city_id")
    def _onchange_city_id(self):
        if self.country_id.code != "BR":
            # TECPORT isolation: native rule, that keeps the city typed or
            # brought from the company when there is no city_id
            return super()._onchange_city_id()
        self.city = self.city_id.name

    def create_company(self):
        self.ensure_one()
        res = super(
            Partner, self.with_context(allow_vat_duplicate=True)
        ).create_company()
        if res and self.is_br_partner:
            parent = self.parent_id
            parent.legal_name = parent.name
            parent.l10n_br_ie_code = self.l10n_br_ie_code
            parent.l10n_br_im_code = self.l10n_br_im_code
        return res

    def _is_br_partner(self):
        """Check if is a Brazilian Partner."""
        if (
            self.country_id
            and self.country_id.code == "BR"
            or self.vat
            and (cnpj_cpf.validar_cnpj(self.vat) or cnpj_cpf.validar_cpf(self.vat))
        ):
            return True
        return False

    def _compute_br_partner(self):
        """Check if is a Brazilian Partner."""
        for record in self:
            record.is_br_partner = record._is_br_partner()
