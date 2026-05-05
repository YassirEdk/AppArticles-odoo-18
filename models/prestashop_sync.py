from odoo import models, fields, api
import requests
import xml.etree.ElementTree as ET
import logging
import re

_logger = logging.getLogger(__name__)

PRESTASHOP_URL = "http://localhost/api"
PRESTASHOP_KEY = "X3UIGGCP8C9L3ULZ9GVGKFS23Z5X3WJE"
AUTH = (PRESTASHOP_KEY, "")
HEADERS = {"Content-Type": "application/xml"}
LANG_ID = 1


# ═════════════════════════════════════════════════════════════════════
# product.category  — add id_prestashop field for bidirectional sync
# ═════════════════════════════════════════════════════════════════════

class ProductCategory(models.Model):
    _inherit = 'product.category'

    id_prestashop = fields.Integer(
        string="PrestaShop ID",
        default=0,
        copy=False,
        index=True,
    )


# ═════════════════════════════════════════════════════════════════════
# product.attribute  — add id_prestashop field for bidirectional sync
# ═════════════════════════════════════════════════════════════════════

class ProductAttribute(models.Model):
    _inherit = 'product.attribute'

    id_prestashop = fields.Integer(
        string="PrestaShop ID",
        default=0,
        copy=False,
        index=True,
    )


class ProductAttributeValue(models.Model):
    _inherit = 'product.attribute.value'

    id_prestashop = fields.Integer(
        string="PrestaShop ID",
        default=0,
        copy=False,
        index=True,
    )


# ═════════════════════════════════════════════════════════════════════
# product.template  — extra field + sync button
# ═════════════════════════════════════════════════════════════════════

class ProductTemplate(models.Model):
    _inherit = 'product.template'

    id_prestashop = fields.Integer(
        string="PrestaShop ID",
        default=0,
        copy=False,
        index=True,
    )

    def action_sync_stock_to_prestashop_from_template(self):
        variants = self.mapped('product_variant_ids')
        if variants:
            return variants.action_sync_stock_to_prestashop()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'Aucune variante',
                'message': "Ce produit n'a aucune variante à synchroniser.",
                'type': 'warning',
                'sticky': False,
            },
        }


# ═════════════════════════════════════════════════════════════════════
# product.product  — extra field + stock sync methods
# ═════════════════════════════════════════════════════════════════════

class ProductProduct(models.Model):
    _inherit = 'product.product'

    id_prestashop_variant = fields.Integer(
        string="PrestaShop Variant ID",
        default=0,
        copy=False,
        index=True,
    )

    def action_sync_stock_to_prestashop(self):
        synced = 0
        for variant in self:
            if not variant.id_prestashop_variant:
                _logger.warning(
                    f"[PS STOCK] Variant '{variant.display_name}' "
                    f"has no PrestaShop variant ID — skipped."
                )
                continue
            try:
                qty = variant.qty_available
                self._push_stock_to_prestashop(
                    variant.product_tmpl_id.id_prestashop,
                    variant.id_prestashop_variant,
                    qty,
                )
                synced += 1
            except Exception as e:
                _logger.error(
                    f"[PS STOCK] Error syncing '{variant.display_name}': {e}"
                )

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'Sync terminé',
                'message': f'{synced} variante(s) synchronisée(s) vers PrestaShop.',
                'type': 'success',
                'sticky': False,
            },
        }

    @api.model
    def _push_stock_to_prestashop(self, ps_product_id, ps_combination_id, qty):
        params = {"display": "full"}
        if ps_combination_id:
            params["filter[id_product_attribute]"] = ps_combination_id
        else:
            params["filter[id_product]"] = ps_product_id
            params["filter[id_product_attribute]"] = 0

        resp = requests.get(
            f"{PRESTASHOP_URL}/stock_availables",
            auth=AUTH,
            params=params,
            timeout=30,
        )
        if resp.status_code != 200:
            _logger.error(
                f"[PS STOCK] GET stock_availables failed: HTTP {resp.status_code}"
            )
            return

        root = ET.fromstring(resp.content)
        stock_elem = root.find(".//stock_available")
        if stock_elem is None:
            _logger.warning(
                f"[PS STOCK] No stock_available record found for "
                f"product={ps_product_id} combination={ps_combination_id}"
            )
            return

        stock_id_elem = stock_elem.find("id")
        if stock_id_elem is None:
            return
        stock_id = stock_id_elem.text

        # ── Read ALL existing fields from PS and echo them back ──
        # PrestaShop requires depends_on_stock (error code 41).
        # We also preserve id_shop and id_warehouse so the correct
        # shop stock record is updated and the quantity shows on the front-end.
        def _text(elem, tag, default="0"):
            e = elem.find(tag)
            return (e.text or default) if e is not None else default

        depends_on_stock = _text(stock_elem, "depends_on_stock", "0")
        out_of_stock     = _text(stock_elem, "out_of_stock",      "2")
        id_shop          = _text(stock_elem, "id_shop",           "1")
        id_warehouse     = _text(stock_elem, "id_warehouse",      "0")

        xml_data = f"""<?xml version="1.0" encoding="UTF-8"?>
<prestashop xmlns:xlink="http://www.w3.org/1999/xlink">
  <stock_available>
    <id>{stock_id}</id>
    <id_product>{ps_product_id}</id_product>
    <id_product_attribute>{ps_combination_id}</id_product_attribute>
    <id_shop>{id_shop}</id_shop>
    <id_warehouse>{id_warehouse}</id_warehouse>
    <quantity>{int(qty)}</quantity>
    <depends_on_stock>{depends_on_stock}</depends_on_stock>
    <out_of_stock>{out_of_stock}</out_of_stock>
  </stock_available>
</prestashop>"""

        _logger.debug(
            f"[PS STOCK] PUT stock_available/{stock_id}: "
            f"product={ps_product_id} combination={ps_combination_id} "
            f"qty={int(qty)} shop={id_shop} warehouse={id_warehouse} "
            f"depends_on_stock={depends_on_stock}"
        )

        resp = requests.put(
            f"{PRESTASHOP_URL}/stock_availables/{stock_id}",
            auth=AUTH,
            headers=HEADERS,
            data=xml_data.encode("utf-8"),
            timeout=30,
        )
        if resp.status_code in [200, 201]:
            _logger.info(
                f"[PS STOCK] Updated stock_available/{stock_id}: "
                f"product={ps_product_id} combination={ps_combination_id} "
                f"qty={int(qty)} shop={id_shop}"
            )
        else:
            _logger.error(
                f"[PS STOCK] PUT stock_availables/{stock_id} failed: "
                f"{resp.text[:300]}"
            )

    @api.model
    def cron_monitor_stock_changes(self):
        variants = self.search([('id_prestashop_variant', '>', 0)])
        _logger.info(f"[PS STOCK CRON] Syncing {len(variants)} variants...")
        variants.action_sync_stock_to_prestashop()
        _logger.info("[PS STOCK CRON] Done.")


# ═════════════════════════════════════════════════════════════════════
# PrestaShop ↔ Odoo Sync Wizard
# ═════════════════════════════════════════════════════════════════════

class PrestashopSync(models.TransientModel):
    _name = "prestashop.sync"
    _description = "Sync Odoo ↔ PrestaShop (Categories, Attributes, Products)"

    result_message           = fields.Text(string="Résultat",                  readonly=True)
    categories_exported      = fields.Integer(string="Catégories exportées",   readonly=True)
    categories_created       = fields.Integer(string="Catégories créées",      readonly=True)
    categories_existing      = fields.Integer(string="Catégories existantes",  readonly=True)
    attributes_exported      = fields.Integer(string="Attributs exportés",     readonly=True)
    values_exported          = fields.Integer(string="Valeurs exportées",      readonly=True)
    attributes_created       = fields.Integer(string="Attributs créés",        readonly=True)
    attributes_existing      = fields.Integer(string="Attributs existants",    readonly=True)
    values_created           = fields.Integer(string="Valeurs créées",         readonly=True)
    values_existing          = fields.Integer(string="Valeurs existantes",     readonly=True)
    products_created         = fields.Integer(string="Produits créés",         readonly=True)
    products_existing        = fields.Integer(string="Produits existants",     readonly=True)
    variants_created         = fields.Integer(string="Variantes créées",       readonly=True)
    variants_existing        = fields.Integer(string="Variantes existantes",   readonly=True)
    errors_count             = fields.Integer(string="Erreurs",                readonly=True)

    # ─────────────────────────────────────────────
    # MAIN BUTTON ACTION
    # ─────────────────────────────────────────────

    def action_sync(self):
        result = {
            'categories_exported':  0,
            'categories_created':   0,
            'categories_existing':  0,
            'attributes_exported':  0,
            'values_exported':      0,
            'attributes_created':   0,
            'attributes_existing':  0,
            'values_created':       0,
            'values_existing':      0,
            'products_created':     0,
            'products_existing':    0,
            'variants_created':     0,
            'variants_existing':    0,
            'errors':               0,
        }

        # ── Step 1: Export new Odoo categories → PrestaShop ──────────
        self._export_categories(result)

        # ── Step 2: Import all PS categories → Odoo (gets PS IDs back)
        self._import_categories(result)

        # ── Step 3: Export new Odoo attributes → PrestaShop ──────────
        self._export_attributes(result)

        # ── Step 4: Import PS attributes → Odoo (gets PS IDs back) ───
        self._import_attributes(result)

        # ── Step 5: Products ──────────────────────────────────────────
        self._import_products(result)

        self.write({
            'categories_exported':  result['categories_exported'],
            'categories_created':   result['categories_created'],
            'categories_existing':  result['categories_existing'],
            'attributes_exported':  result['attributes_exported'],
            'values_exported':      result['values_exported'],
            'attributes_created':   result['attributes_created'],
            'attributes_existing':  result['attributes_existing'],
            'values_created':       result['values_created'],
            'values_existing':      result['values_existing'],
            'products_created':     result['products_created'],
            'products_existing':    result['products_existing'],
            'variants_created':     result['variants_created'],
            'variants_existing':    result['variants_existing'],
            'errors_count':         result['errors'],
            'result_message': (
                f"Sync Odoo ↔ PrestaShop terminé!\n\n"
                f"── EXPORT Odoo → PrestaShop ────\n"
                f"  Catégories exportées : {result['categories_exported']}\n"
                f"  Attributs exportés   : {result['attributes_exported']}\n"
                f"  Valeurs exportées    : {result['values_exported']}\n\n"
                f"── IMPORT PrestaShop → Odoo ────\n"
                f"── CATÉGORIES ──────────────────\n"
                f"  Créées    : {result['categories_created']}\n"
                f"  Existantes: {result['categories_existing']}\n\n"
                f"── ATTRIBUTS ───────────────────\n"
                f"  Créés     : {result['attributes_created']}\n"
                f"  Existants : {result['attributes_existing']}\n\n"
                f"── VALEURS D'ATTRIBUTS ─────────\n"
                f"  Créées    : {result['values_created']}\n"
                f"  Existantes: {result['values_existing']}\n\n"
                f"── PRODUITS ────────────────────\n"
                f"  Créés     : {result['products_created']}\n"
                f"  Existants : {result['products_existing']}\n\n"
                f"── VARIANTES ───────────────────\n"
                f"  Créées    : {result['variants_created']}\n"
                f"  Existantes: {result['variants_existing']}\n\n"
                f"── ERREURS ─────────────────────\n"
                f"  Erreurs   : {result['errors']}"
            ),
        })

        return {
            'type': 'ir.actions.act_window',
            'res_model': 'prestashop.sync',
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }

    # ─────────────────────────────────────────────
    # EXPORT: Odoo categories → PrestaShop
    # ─────────────────────────────────────────────

    @api.model
    def _export_categories(self, result):
        """
        Push Odoo product.category records that have no id_prestashop yet
        to PrestaShop via POST /categories.
        Processes parents before children (up to 20 passes).
        After creation, saves the new PS id back on the Odoo record.
        """
        _logger.info("[Odoo→PS] Exporting new categories to PrestaShop...")

        # Fetch the current PS category tree so we can resolve parent PS IDs
        # (for categories whose Odoo parent already exists in PS)
        ps_name_to_id = self._fetch_ps_category_name_map()

        # All Odoo categories without a PrestaShop ID yet
        cats_to_export = self.env['product.category'].search([
            ('id_prestashop', '=', 0),
        ])

        if not cats_to_export:
            _logger.info("[Odoo→PS] No new categories to export.")
            return

        _logger.info(f"[Odoo→PS] {len(cats_to_export)} categories to export.")

        # We may need multiple passes: a child can only be created after its
        # parent has been pushed and has received a PS id.
        remaining = list(cats_to_export)
        for _pass in range(20):
            if not remaining:
                break
            progress = False
            next_remaining = []
            for cat in remaining:
                ps_parent_id = self._resolve_ps_parent_id(cat, ps_name_to_id)
                if ps_parent_id is None:
                    # Parent not yet in PS — retry later
                    next_remaining.append(cat)
                    continue

                new_ps_id = self._create_ps_category(cat.name, ps_parent_id)
                if new_ps_id:
                    cat.write({'id_prestashop': new_ps_id})
                    # Add to local map so children in the same run can find it
                    ps_name_to_id[cat.name.lower()] = new_ps_id
                    result['categories_exported'] += 1
                    _logger.info(
                        f"[Odoo→PS] Category exported: '{cat.name}' → PS ID {new_ps_id}"
                    )
                    progress = True
                else:
                    result['errors'] += 1
                    next_remaining.append(cat)

            remaining = next_remaining
            if not progress:
                _logger.warning(
                    f"[Odoo→PS] {len(remaining)} categories could not be exported "
                    f"(parent missing in PS?)"
                )
                result['errors'] += len(remaining)
                break

    def _fetch_ps_category_name_map(self):
        """
        Return {name_lower: ps_id} for all existing PS categories.
        Used to resolve parent IDs during export.
        """
        name_map = {}
        try:
            resp = requests.get(
                f"{PRESTASHOP_URL}/categories",
                auth=AUTH,
                params={"display": "full", "limit": "10000"},
                timeout=60,
            )
            if resp.status_code != 200:
                return name_map
            root = ET.fromstring(resp.content)
            for cat in root.findall(".//category"):
                id_elem   = cat.find("id")
                name_elem = cat.find(f".//name/language[@id='{LANG_ID}']")
                if id_elem is not None and name_elem is not None and name_elem.text:
                    name_map[name_elem.text.strip().lower()] = int(id_elem.text)
        except Exception as e:
            _logger.error(f"[Odoo→PS] Error fetching PS category map: {e}")
        return name_map

    def _resolve_ps_parent_id(self, odoo_cat, ps_name_to_id):
        """
        Return the PrestaShop parent category ID for an Odoo category.

        Logic:
          - No Odoo parent (top-level)  → PS "Home" category (id=2)
          - Odoo parent already has id_prestashop  → use it directly
          - Odoo parent name matches a PS category → use that PS id
          - Otherwise → return None (parent not ready yet)
        """
        PS_HOME_ID = 2

        if not odoo_cat.parent_id or odoo_cat.parent_id.name == 'All':
            return PS_HOME_ID

        parent = odoo_cat.parent_id

        # Already linked
        if parent.id_prestashop:
            return parent.id_prestashop

        # Name match in the PS map (case-insensitive)
        ps_id = ps_name_to_id.get(parent.name.strip().lower())
        if ps_id:
            # Opportunistically save the link
            parent.write({'id_prestashop': ps_id})
            return ps_id

        # Parent not yet in PS
        return None

    def _create_ps_category(self, name, ps_parent_id):
        """
        POST /categories with the minimal required XML.
        Returns the new PrestaShop category ID, or None on failure.
        """
        xml_data = f"""<?xml version="1.0" encoding="UTF-8"?>
<prestashop xmlns:xlink="http://www.w3.org/1999/xlink">
  <category>
    <id_parent>{ps_parent_id}</id_parent>
    <active><![CDATA[1]]></active>
    <name>
      <language id="{LANG_ID}"><![CDATA[{name}]]></language>
    </name>
    <link_rewrite>
      <language id="{LANG_ID}"><![CDATA[{self._slugify(name)}]]></language>
    </link_rewrite>
  </category>
</prestashop>"""

        try:
            resp = requests.post(
                f"{PRESTASHOP_URL}/categories",
                auth=AUTH,
                headers=HEADERS,
                data=xml_data.encode("utf-8"),
                timeout=30,
            )
            if resp.status_code in [200, 201]:
                root = ET.fromstring(resp.content)
                id_elem = root.find(".//category/id")
                if id_elem is not None and id_elem.text:
                    return int(id_elem.text)
                _logger.warning(
                    f"[Odoo→PS] Category '{name}' created but no ID returned."
                )
            else:
                _logger.error(
                    f"[Odoo→PS] POST /categories failed for '{name}': "
                    f"HTTP {resp.status_code} — {resp.text[:300]}"
                )
        except Exception as e:
            _logger.error(f"[Odoo→PS] Exception creating category '{name}': {e}")
        return None

    @staticmethod
    def _slugify(text):
        """Convert a category name to a URL-safe slug for PrestaShop."""
        import unicodedata
        text = unicodedata.normalize('NFKD', text)
        text = text.encode('ascii', 'ignore').decode('ascii')
        text = re.sub(r'[^\w\s-]', '', text).strip().lower()
        return re.sub(r'[\s_-]+', '-', text) or 'category'


    # ─────────────────────────────────────────────
    # EXPORT: Odoo attributes → PrestaShop
    # ─────────────────────────────────────────────

    @api.model
    def _export_attributes(self, result):
        """
        Push Odoo product.attribute records to PrestaShop.
        - Attributes with id_prestashop=0 are always exported.
        - Attributes with id_prestashop>0 are verified against PS;
          if they no longer exist in PS they are reset and re-exported.
        Then push each attribute value via POST /product_option_values.
        Saves the returned PS IDs back on the Odoo records.
        """
        _logger.info("[Odoo->PS] Exporting attributes to PrestaShop...")

        # Fetch all existing PS attribute IDs in one call
        ps_existing_ids = set()
        try:
            resp_check = requests.get(
                f"{PRESTASHOP_URL}/product_options",
                auth=AUTH,
                params={"display": "full", "limit": "10000"},
                timeout=30,
            )
            if resp_check.status_code == 200:
                root_check = ET.fromstring(resp_check.content)
                for opt in root_check.findall(".//product_option"):
                    id_elem = opt.find("id")
                    if id_elem is not None and id_elem.text:
                        ps_existing_ids.add(int(id_elem.text))
        except Exception as e:
            _logger.error(f"[Odoo->PS] Error fetching PS attribute IDs: {e}")

        # Reset ghost attributes (have PS ID but don't exist in PS anymore)
        all_attrs = self.env['product.attribute'].search([])
        ghost_attrs = all_attrs.filtered(
            lambda a: a.id_prestashop and a.id_prestashop not in ps_existing_ids
        )
        if ghost_attrs:
            _logger.warning(
                f"[Odoo->PS] {len(ghost_attrs)} attribute(s) have PS IDs "
                f"but don't exist in PS anymore - resetting and re-exporting."
            )
            for attr in ghost_attrs:
                attr.value_ids.write({'id_prestashop': 0})
            ghost_attrs.write({'id_prestashop': 0})

        # Find all attributes that need export
        attrs_to_export = self.env['product.attribute'].search([
            ('id_prestashop', '=', 0),
        ])

        if not attrs_to_export:
            _logger.info("[Odoo->PS] No new attributes to export.")
            return

        _logger.info(f"[Odoo->PS] {len(attrs_to_export)} attributes to export.")

        for attr in attrs_to_export:
            new_ps_id = self._create_ps_attribute(attr.name)
            if not new_ps_id:
                result['errors'] += 1
                continue

            attr.write({'id_prestashop': new_ps_id})
            result['attributes_exported'] += 1
            _logger.info(
                f"[Odoo→PS] Attribute exported: '{attr.name}' → PS ID {new_ps_id}"
            )

            # Export each value that has no PS ID yet
            values_to_export = attr.value_ids.filtered(
                lambda v: not v.id_prestashop
            )
            for val in values_to_export:
                new_val_ps_id = self._create_ps_attribute_value(
                    val.name, new_ps_id
                )
                if not new_val_ps_id:
                    result['errors'] += 1
                    continue
                val.write({'id_prestashop': new_val_ps_id})
                result['values_exported'] += 1
                _logger.info(
                    f"[Odoo→PS] Value exported: '{val.name}' "
                    f"(attr: '{attr.name}') → PS ID {new_val_ps_id}"
                )

    def _create_ps_attribute(self, name):
        """
        POST /product_options — creates an attribute group in PrestaShop.
        Returns the new PS ID, or None on failure.
        """
        xml_data = f"""<?xml version="1.0" encoding="UTF-8"?>
<prestashop xmlns:xlink="http://www.w3.org/1999/xlink">
  <product_option>
    <is_color_group><![CDATA[0]]></is_color_group>
    <group_type><![CDATA[select]]></group_type>
    <name>
      <language id="{LANG_ID}"><![CDATA[{name}]]></language>
    </name>
    <public_name>
      <language id="{LANG_ID}"><![CDATA[{name}]]></language>
    </public_name>
  </product_option>
</prestashop>"""

        try:
            resp = requests.post(
                f"{PRESTASHOP_URL}/product_options",
                auth=AUTH,
                headers=HEADERS,
                data=xml_data.encode("utf-8"),
                timeout=30,
            )
            if resp.status_code in [200, 201]:
                root = ET.fromstring(resp.content)
                id_elem = root.find(".//product_option/id")
                if id_elem is not None and id_elem.text:
                    return int(id_elem.text)
                _logger.warning(
                    f"[Odoo→PS] Attribute '{name}' created but no ID returned."
                )
            else:
                _logger.error(
                    f"[Odoo→PS] POST /product_options failed for '{name}': "
                    f"HTTP {resp.status_code} — {resp.text[:300]}"
                )
        except Exception as e:
            _logger.error(f"[Odoo→PS] Exception creating attribute '{name}': {e}")
        return None

    def _create_ps_attribute_value(self, name, ps_attr_id):
        """
        POST /product_option_values — creates an attribute value in PrestaShop.
        Returns the new PS ID, or None on failure.
        """
        xml_data = f"""<?xml version="1.0" encoding="UTF-8"?>
<prestashop xmlns:xlink="http://www.w3.org/1999/xlink">
  <product_option_value>
    <id_attribute_group>{ps_attr_id}</id_attribute_group>
    <color><![CDATA[]]></color>
    <name>
      <language id="{LANG_ID}"><![CDATA[{name}]]></language>
    </name>
  </product_option_value>
</prestashop>"""

        try:
            resp = requests.post(
                f"{PRESTASHOP_URL}/product_option_values",
                auth=AUTH,
                headers=HEADERS,
                data=xml_data.encode("utf-8"),
                timeout=30,
            )
            if resp.status_code in [200, 201]:
                root = ET.fromstring(resp.content)
                id_elem = root.find(".//product_option_value/id")
                if id_elem is not None and id_elem.text:
                    return int(id_elem.text)
                _logger.warning(
                    f"[Odoo→PS] Value '{name}' created but no ID returned."
                )
            else:
                _logger.error(
                    f"[Odoo→PS] POST /product_option_values failed for '{name}': "
                    f"HTTP {resp.status_code} — {resp.text[:300]}"
                )
        except Exception as e:
            _logger.error(
                f"[Odoo→PS] Exception creating attribute value '{name}': {e}"
            )
        return None

    # ─────────────────────────────────────────────
    # 1. IMPORT CATEGORIES  PrestaShop → Odoo
    # ─────────────────────────────────────────────

    @api.model
    def _import_categories(self, result):
        """
        GET /categories?display=full from PrestaShop.
        Recreate the full hierarchy in Odoo product.category.
        Also writes back id_prestashop on Odoo records so the link is stored.
        Skips PS built-in root categories (id <= 2).
        """
        _logger.info("[PS→Odoo] Fetching categories from PrestaShop...")
        try:
            resp = requests.get(
                f"{PRESTASHOP_URL}/categories",
                auth=AUTH,
                params={"display": "full", "limit": "10000"},
                timeout=60,
            )
            if resp.status_code != 200:
                _logger.error(
                    f"[PS→Odoo] GET /categories failed: HTTP {resp.status_code}"
                )
                result['errors'] += 1
                return

            root = ET.fromstring(resp.content)
            ps_cats = root.findall(".//category")

            ps_cat_map = {}
            for cat in ps_cats:
                cat_id_elem = cat.find("id")
                parent_elem = cat.find("id_parent")
                name_elem   = cat.find(f".//name/language[@id='{LANG_ID}']")
                if cat_id_elem is None or name_elem is None:
                    continue
                ps_id = int(cat_id_elem.text)
                if ps_id <= 2:
                    continue
                ps_cat_map[ps_id] = {
                    'name':      (name_elem.text or "").strip(),
                    'id_parent': int(parent_elem.text) if parent_elem is not None else 2,
                    'odoo_id':   None,
                }

            _logger.info(
                f"[PS→Odoo] {len(ps_cat_map)} categories found in PrestaShop"
            )

            remaining = set(ps_cat_map.keys())
            for _pass in range(20):
                if not remaining:
                    break
                progress = False
                for ps_id in list(remaining):
                    info         = ps_cat_map[ps_id]
                    parent_ps_id = info['id_parent']

                    if parent_ps_id <= 2:
                        odoo_parent_id = self.env.ref(
                            'product.product_category_all'
                        ).id
                    else:
                        parent_info = ps_cat_map.get(parent_ps_id)
                        if parent_info is None or parent_info['odoo_id'] is None:
                            continue
                        odoo_parent_id = parent_info['odoo_id']

                    # Search first by id_prestashop (most reliable link)
                    odoo_cat = self.env['product.category'].search([
                        ('id_prestashop', '=', ps_id),
                    ], limit=1)

                    # Fallback: match by name + parent
                    if not odoo_cat:
                        odoo_cat = self.env['product.category'].search([
                            ('name',      '=',  info['name']),
                            ('parent_id', '=',  odoo_parent_id),
                        ], limit=1)

                    if odoo_cat:
                        # Always write back the PS id so future runs skip re-creation
                        if not odoo_cat.id_prestashop:
                            odoo_cat.write({'id_prestashop': ps_id})
                        result['categories_existing'] += 1
                    else:
                        odoo_cat = self.env['product.category'].create({
                            'name':         info['name'],
                            'parent_id':    odoo_parent_id,
                            'id_prestashop': ps_id,
                        })
                        result['categories_created'] += 1
                        _logger.info(
                            f"[PS→Odoo] Category created: '{info['name']}' "
                            f"(PS ID {ps_id})"
                        )

                    ps_cat_map[ps_id]['odoo_id'] = odoo_cat.id
                    remaining.discard(ps_id)
                    progress = True

                if not progress:
                    _logger.warning(
                        f"[PS→Odoo] {len(remaining)} categories could not be resolved"
                    )
                    result['errors'] += len(remaining)
                    break

        except Exception as e:
            _logger.error(f"[PS→Odoo] Exception in _import_categories: {e}")
            result['errors'] += 1

    # ─────────────────────────────────────────────
    # 2. IMPORT ATTRIBUTES  PrestaShop → Odoo
    # ─────────────────────────────────────────────

    @api.model
    def _import_attributes(self, result):
        _logger.info("[PS→Odoo] Fetching attributes from PrestaShop...")
        try:
            resp = requests.get(
                f"{PRESTASHOP_URL}/product_options",
                auth=AUTH,
                params={"display": "full", "limit": "10000"},
                timeout=60,
            )
            if resp.status_code != 200:
                _logger.error(
                    f"[PS→Odoo] GET /product_options failed: HTTP {resp.status_code}"
                )
                result['errors'] += 1
                return

            root = ET.fromstring(resp.content)
            for opt in root.findall(".//product_option"):
                opt_id_elem = opt.find("id")
                name_elem   = opt.find(f".//name/language[@id='{LANG_ID}']")
                if opt_id_elem is None or name_elem is None:
                    continue

                ps_attr_id = int(opt_id_elem.text)
                attr_name  = (name_elem.text or "").strip()
                if not attr_name:
                    continue

                odoo_attr = self.env['product.attribute'].search(
                    [('name', '=ilike', attr_name)], limit=1
                )
                if odoo_attr:
                    result['attributes_existing'] += 1
                else:
                    odoo_attr = self.env['product.attribute'].create({
                        'name':           attr_name,
                        'create_variant': 'always',
                    })
                    result['attributes_created'] += 1
                    _logger.info(f"[PS→Odoo] Attribute created: '{attr_name}'")

                self._import_attribute_values(ps_attr_id, odoo_attr, result)

        except Exception as e:
            _logger.error(f"[PS→Odoo] Exception in _import_attributes: {e}")
            result['errors'] += 1

    @api.model
    def _import_attribute_values(self, ps_attr_id, odoo_attr, result):
        try:
            resp = requests.get(
                f"{PRESTASHOP_URL}/product_option_values",
                auth=AUTH,
                params={
                    "filter[id_attribute_group]": ps_attr_id,
                    "display": "full",
                    "limit": "10000",
                },
                timeout=30,
            )
            if resp.status_code != 200:
                return

            root = ET.fromstring(resp.content)
            for val in root.findall(".//product_option_value"):
                name_elem = val.find(f".//name/language[@id='{LANG_ID}']")
                if name_elem is None or not name_elem.text:
                    continue
                value_name = name_elem.text.strip()
                if not value_name:
                    continue

                existing = self.env['product.attribute.value'].search([
                    ('name',         '=ilike', value_name),
                    ('attribute_id', '=',      odoo_attr.id),
                ], limit=1)

                if existing:
                    result['values_existing'] += 1
                else:
                    self.env['product.attribute.value'].create({
                        'name':         value_name,
                        'attribute_id': odoo_attr.id,
                    })
                    result['values_created'] += 1

        except Exception as e:
            _logger.error(
                f"[PS→Odoo] Exception fetching values for attr {ps_attr_id}: {e}"
            )
            result['errors'] += 1

    # ─────────────────────────────────────────────
    # 3. IMPORT PRODUCTS  PrestaShop → Odoo
    # ─────────────────────────────────────────────

    @api.model
    def _import_products(self, result):
        _logger.info("[PS→Odoo] Fetching products from PrestaShop...")
        try:
            resp = requests.get(
                f"{PRESTASHOP_URL}/products",
                auth=AUTH,
                params={"display": "full", "limit": "10000"},
                timeout=120,
            )
            if resp.status_code != 200:
                _logger.error(
                    f"[PS→Odoo] GET /products failed: HTTP {resp.status_code}"
                )
                result['errors'] += 1
                return

            root = ET.fromstring(resp.content)
            ps_products = root.findall(".//product")
            _logger.info(
                f"[PS→Odoo] {len(ps_products)} products found in PrestaShop"
            )

            for product in ps_products:
                try:
                    ps_id_elem  = product.find("id")
                    name_elem   = product.find(f".//name/language[@id='{LANG_ID}']")
                    ref_elem    = product.find("reference")
                    price_elem  = product.find("price")
                    ean_elem    = product.find("ean13")
                    desc_elem   = product.find(f".//description_short/language[@id='{LANG_ID}']")

                    if ps_id_elem is None or name_elem is None:
                        continue

                    ps_id  = int(ps_id_elem.text)
                    name   = (name_elem.text or "").strip()
                    ref    = (ref_elem.text or "").strip()  if ref_elem   is not None else ""
                    price  = float(price_elem.text)         if price_elem is not None and price_elem.text else 0.0
                    ean    = (ean_elem.text or "").strip()  if ean_elem   is not None else ""
                    desc   = (desc_elem.text or "").strip() if desc_elem  is not None else ""

                    if not name:
                        continue

                    odoo_tmpl = None
                    odoo_tmpl = self.env['product.template'].search(
                        [('id_prestashop', '=', ps_id)], limit=1
                    )
                    if not odoo_tmpl and ref:
                        odoo_tmpl = self.env['product.template'].search(
                            [('default_code', '=', ref)], limit=1
                        )
                    if not odoo_tmpl and ean:
                        odoo_tmpl = self.env['product.template'].search(
                            [('barcode', '=', ean)], limit=1
                        )
                    if not odoo_tmpl:
                        odoo_tmpl = self.env['product.template'].search(
                            [('name', '=ilike', name)], limit=1
                        )

                    vals = {
                        'name':          name,
                        'list_price':    price,
                        'id_prestashop': ps_id,
                        'type':          'product',
                    }
                    if ref:
                        vals['default_code'] = ref
                    if ean:
                        vals['barcode'] = ean
                    if desc:
                        vals['description_sale'] = desc

                    if odoo_tmpl:
                        odoo_tmpl.write(vals)
                        result['products_existing'] += 1
                    else:
                        odoo_tmpl = self.env['product.template'].create(vals)
                        result['products_created'] += 1
                        _logger.info(
                            f"[PS→Odoo] Product created: '{name}' (PS ID {ps_id})"
                        )

                    self._import_combinations(ps_id, odoo_tmpl, result)

                except Exception as e:
                    _logger.error(f"[PS→Odoo] Error importing product: {e}")
                    result['errors'] += 1

        except Exception as e:
            _logger.error(f"[PS→Odoo] Exception in _import_products: {e}")
            result['errors'] += 1

    @api.model
    def _import_combinations(self, ps_product_id, odoo_tmpl, result):
        """
        Fetch PS combinations for a product and link them to Odoo variants.

        Matching priority:
          1. Already linked  (id_prestashop_variant == combo_id)
          2. Internal ref    (default_code == combo reference)
          3. Barcode         (barcode == combo ean13)
          4. Attribute values (match PS option values → Odoo attribute values)

        We NEVER fall back to "first variant" — that caused wrong IDs being
        saved across all variants of the same product.
        """
        try:
            resp = requests.get(
                f"{PRESTASHOP_URL}/combinations",
                auth=AUTH,
                params={
                    "filter[id_product]": ps_product_id,
                    "display": "full",
                    "limit": "10000",
                },
                timeout=30,
            )
            if resp.status_code != 200:
                return

            root = ET.fromstring(resp.content)
            combos = root.findall(".//combination")

            for combo in combos:
                try:
                    combo_id_elem  = combo.find("id")
                    combo_ref_elem = combo.find("reference")
                    combo_ean_elem = combo.find("ean13")

                    if combo_id_elem is None:
                        continue

                    combo_id  = int(combo_id_elem.text)
                    combo_ref = (combo_ref_elem.text or "").strip() if combo_ref_elem is not None else ""
                    combo_ean = (combo_ean_elem.text or "").strip() if combo_ean_elem is not None else ""

                    odoo_variant = None

                    # ── 1. Already linked ────────────────────────────────────
                    odoo_variant = self.env['product.product'].search([
                        ('id_prestashop_variant', '=', combo_id),
                    ], limit=1)

                    # ── 2. Match by internal reference ───────────────────────
                    if not odoo_variant and combo_ref:
                        odoo_variant = self.env['product.product'].search([
                            ('default_code',    '=', combo_ref),
                            ('product_tmpl_id', '=', odoo_tmpl.id),
                        ], limit=1)

                    # ── 3. Match by barcode ───────────────────────────────────
                    if not odoo_variant and combo_ean:
                        odoo_variant = self.env['product.product'].search([
                            ('barcode',         '=', combo_ean),
                            ('product_tmpl_id', '=', odoo_tmpl.id),
                        ], limit=1)

                    # ── 4. Match by attribute values ──────────────────────────
                    if not odoo_variant:
                        odoo_variant = self._match_variant_by_attributes(
                            combo, odoo_tmpl
                        )

                    # ── Save link if found ────────────────────────────────────
                    if odoo_variant:
                        update_vals = {'id_prestashop_variant': combo_id}
                        if combo_ref:
                            update_vals['default_code'] = combo_ref
                        if combo_ean:
                            update_vals['barcode'] = combo_ean
                        odoo_variant.write(update_vals)
                        result['variants_existing'] += 1
                        _logger.info(
                            f"[PS→Odoo] Linked combination {combo_id} "
                            f"→ variant '{odoo_variant.display_name}'"
                        )
                    else:
                        # Cannot match — log and skip rather than guess
                        _logger.warning(
                            f"[PS→Odoo] Could not match PS combination {combo_id} "
                            f"(ref='{combo_ref}') to any Odoo variant of "
                            f"'{odoo_tmpl.name}' — skipped."
                        )
                        result['variants_created'] += 1

                except Exception as e:
                    _logger.error(f"[PS→Odoo] Error importing combination: {e}")
                    result['errors'] += 1

        except Exception as e:
            _logger.error(
                f"[PS→Odoo] Exception fetching combinations for "
                f"PS product {ps_product_id}: {e}"
            )
            result['errors'] += 1

    @api.model
    def _match_variant_by_attributes(self, combo_elem, odoo_tmpl):
        """
        Try to find the Odoo product.product variant that matches a PS combination
        by comparing the combination's product_option_values to the variant's
        attribute value names.

        Returns a single product.product record or None.
        """
        try:
            # Collect PS option value IDs from the combination XML
            ps_value_ids = []
            for assoc in combo_elem.findall(".//product_option_values/product_option_value"):
                id_elem = assoc.find("id")
                if id_elem is not None and id_elem.text:
                    ps_value_ids.append(int(id_elem.text))

            if not ps_value_ids:
                return None

            # Fetch the names of those PS option values
            ps_value_names = set()
            for ps_val_id in ps_value_ids:
                resp = requests.get(
                    f"{PRESTASHOP_URL}/product_option_values/{ps_val_id}",
                    auth=AUTH,
                    params={"display": "full"},
                    timeout=10,
                )
                if resp.status_code == 200:
                    r = ET.fromstring(resp.content)
                    name_elem = r.find(f".//name/language[@id='{LANG_ID}']")
                    if name_elem is not None and name_elem.text:
                        ps_value_names.add(name_elem.text.strip().lower())

            if not ps_value_names:
                return None

            # Find the Odoo variant whose attribute value names match exactly
            for variant in odoo_tmpl.product_variant_ids:
                odoo_value_names = {
                    v.name.strip().lower()
                    for v in variant.product_template_attribute_value_ids.mapped(
                        'product_attribute_value_id'
                    )
                }
                if odoo_value_names == ps_value_names:
                    return variant

        except Exception as e:
            _logger.warning(
                f"[PS→Odoo] _match_variant_by_attributes error: {e}"
            )
        return None