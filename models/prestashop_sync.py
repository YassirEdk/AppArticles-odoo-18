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
# Add id_prestashop field to product.template
# ═════════════════════════════════════════════════════════════════════

class ProductTemplate(models.Model):
    _inherit = 'product.template'

    id_prestashop = fields.Integer(
        string="PrestaShop ID",
        default=0,
        copy=False,
        index=True,
    )


class ProductProduct(models.Model):
    _inherit = 'product.product'

    id_prestashop_variant = fields.Integer(
        string="PrestaShop Variant ID",
        default=0,
        copy=False,
        index=True,
    )


class ProductTemplateSyncButton(models.Model):
    _inherit = 'product.template'

    def action_sync_stock_to_prestashop_from_template(self):
        """
        Bridge method: called from the product.template form button.
        Delegates to action_sync_stock_to_prestashop on product.product.
        """
        variants = self.mapped('product_variant_ids')
        if variants:
            return variants.action_sync_stock_to_prestashop()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'Aucune variante',
                'message': 'Ce produit n\'a aucune variante à synchroniser.',
                'type': 'warning',
                'sticky': False,
            }
        }


# ═════════════════════════════════════════════════════════════════════
# PrestaShop Sync Wizard
# ═════════════════════════════════════════════════════════════════════

class PrestashopSync(models.TransientModel):
    _name = "prestashop.sync"
    _description = "PrestaShop Sync - Categories, Attributes & Products"

    # ── Result fields ──
    result_message       = fields.Text(string="Résultat", readonly=True)
    categories_created   = fields.Integer(string="Catégories créées", readonly=True)
    categories_existing  = fields.Integer(string="Catégories existantes", readonly=True)
    attributes_created   = fields.Integer(string="Attributs créés", readonly=True)
    attributes_existing  = fields.Integer(string="Attributs existants", readonly=True)
    values_created       = fields.Integer(string="Valeurs créées", readonly=True)
    values_existing      = fields.Integer(string="Valeurs existantes", readonly=True)
    products_linked      = fields.Integer(string="Produits liés", readonly=True)
    products_total_ps    = fields.Integer(string="Produits PrestaShop", readonly=True)
    variants_linked      = fields.Integer(string="Variantes liées", readonly=True)
    variants_total_ps    = fields.Integer(string="Variantes PrestaShop", readonly=True)
    errors_count         = fields.Integer(string="Erreurs", readonly=True)

    # ─────────────────────────────────────────────
    # BUTTON ACTION
    # ─────────────────────────────────────────────

    def action_sync(self):
        """Sync categories, attributes, and fetch PrestaShop product/variant IDs."""
        result = self._sync_categories_and_attributes()

        # Fetch PrestaShop product + variant IDs and link them to Odoo
        ps_result = self._sync_prestashop_ids()
        result['products_linked'] = ps_result.get('products_linked', 0)
        result['products_total_ps'] = ps_result.get('products_total_ps', 0)
        result['variants_linked'] = ps_result.get('variants_linked', 0)
        result['variants_total_ps'] = ps_result.get('variants_total_ps', 0)
        result['errors'] += ps_result.get('errors', 0)

        self.write({
            'categories_created':  result.get('categories_created', 0),
            'categories_existing': result.get('categories_existing', 0),
            'attributes_created':  result.get('attributes_created', 0),
            'attributes_existing': result.get('attributes_existing', 0),
            'values_created':      result.get('values_created', 0),
            'values_existing':     result.get('values_existing', 0),
            'products_linked':     result.get('products_linked', 0),
            'products_total_ps':   result.get('products_total_ps', 0),
            'variants_linked':     result.get('variants_linked', 0),
            'variants_total_ps':   result.get('variants_total_ps', 0),
            'errors_count':        result.get('errors', 0),
            'result_message': (
                f"Synchronisation terminee!\n\n"
                f"── CATEGORIES ──────────────────\n"
                f"  Creees    : {result.get('categories_created', 0)}\n"
                f"  Existantes: {result.get('categories_existing', 0)}\n\n"
                f"── ATTRIBUTS ───────────────────\n"
                f"  Crees     : {result.get('attributes_created', 0)}\n"
                f"  Existants : {result.get('attributes_existing', 0)}\n\n"
                f"── VALEURS D'ATTRIBUTS ─────────\n"
                f"  Creees    : {result.get('values_created', 0)}\n"
                f"  Existantes: {result.get('values_existing', 0)}\n\n"
                f"── PRODUITS (depuis PrestaShop) ─\n"
                f"  Total PS  : {result.get('products_total_ps', 0)}\n"
                f"  Liés      : {result.get('products_linked', 0)}\n\n"
                f"── VARIANTES (depuis PrestaShop) \n"
                f"  Total PS  : {result.get('variants_total_ps', 0)}\n"
                f"  Liées     : {result.get('variants_linked', 0)}\n\n"
                f"── ERREURS ─────────────────────\n"
                f"  Erreurs   : {result.get('errors', 0)}"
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
    # MAIN SYNC (Categories & Attributes → PrestaShop)
    # ─────────────────────────────────────────────

    @api.model
    def _sync_categories_and_attributes(self):
        """
        Read all categories and attributes from Odoo,
        create missing ones in PrestaShop.
        """
        result = {
            'categories_created': 0,
            'categories_existing': 0,
            'attributes_created': 0,
            'attributes_existing': 0,
            'values_created': 0,
            'values_existing': 0,
            'errors': 0,
        }

        # ── 1. Sync all product categories ──────────────────────────────────
        _logger.info("[PS SYNC] Starting category sync...")

        all_categories = self.env['product.category'].search([])
        _logger.info(f"[PS SYNC] Found {len(all_categories)} categories in Odoo")

        for cat in all_categories:
            if cat.name in ['All', 'All / Saleable']:
                continue
            try:
                self._sync_category_hierarchy(cat, result)
            except Exception as e:
                _logger.error(f"[PS SYNC] Error syncing category '{cat.name}': {e}")
                result['errors'] += 1

        # ── 2. Sync all product attributes ──────────────────────────────────
        _logger.info("[PS SYNC] Starting attribute sync...")

        all_attributes = self.env['product.attribute'].search([])
        _logger.info(f"[PS SYNC] Found {len(all_attributes)} attributes in Odoo")

        for attribute in all_attributes:
            try:
                if "color" in attribute.name.lower() or "couleur" in attribute.name.lower():
                    ps_attr_name = "Color"
                elif "size" in attribute.name.lower() or "taille" in attribute.name.lower():
                    ps_attr_name = "Size"
                else:
                    ps_attr_name = attribute.name

                ps_attr_id, created = self._get_or_create_attribute(ps_attr_name)

                if ps_attr_id is None:
                    result['errors'] += 1
                    continue

                if created:
                    result['attributes_created'] += 1
                    _logger.info(f"[PS SYNC] Attribute created: '{ps_attr_name}'")
                else:
                    result['attributes_existing'] += 1

                for value in attribute.value_ids:
                    try:
                        val_id, val_created = self._get_or_create_attribute_value(
                            ps_attr_id, value.name
                        )
                        if val_id is None:
                            result['errors'] += 1
                        elif val_created:
                            result['values_created'] += 1
                            _logger.info(
                                f"[PS SYNC] Value created: '{value.name}' "
                                f"for attribute '{ps_attr_name}'"
                            )
                        else:
                            result['values_existing'] += 1
                    except Exception as e:
                        _logger.error(
                            f"[PS SYNC] Error syncing value '{value.name}': {e}"
                        )
                        result['errors'] += 1

            except Exception as e:
                _logger.error(
                    f"[PS SYNC] Error syncing attribute '{attribute.name}': {e}"
                )
                result['errors'] += 1

        _logger.info(
            f"[PS SYNC] Done — "
            f"Categories: {result['categories_created']} created / "
            f"{result['categories_existing']} existing | "
            f"Attributes: {result['attributes_created']} created / "
            f"{result['attributes_existing']} existing | "
            f"Values: {result['values_created']} created / "
            f"{result['values_existing']} existing | "
            f"Errors: {result['errors']}"
        )

        return result

    # ─────────────────────────────────────────────
    # FETCH PRESTASHOP PRODUCT IDS → Odoo
    # ─────────────────────────────────────────────

    @api.model
    def _sync_prestashop_ids(self):
        """
        Fetch all products and combinations from PrestaShop via API,
        match them to Odoo products and store:
          - id_prestashop on product.template
          - id_prestashop_variant on product.product
        """
        result = {
            'products_linked': 0,
            'products_total_ps': 0,
            'variants_linked': 0,
            'variants_total_ps': 0,
            'errors': 0,
        }

        # ── 1. Sync product IDs (product.template) ─────────────────────
        _logger.info("[PS SYNC] Fetching products from PrestaShop...")

        try:
            resp = requests.get(
                f"{PRESTASHOP_URL}/products",
                auth=AUTH,
                params={"display": "full", "limit": "10000"},
                timeout=120,
            )
            if resp.status_code != 200:
                _logger.error(
                    f"[PS SYNC] Failed to fetch products: HTTP {resp.status_code}"
                )
                result['errors'] += 1
                return result

            root = ET.fromstring(resp.content)
            ps_products = root.findall(".//product")
            result['products_total_ps'] = len(ps_products)

            _logger.info(
                f"[PS SYNC] Found {len(ps_products)} products in PrestaShop"
            )

            for product in ps_products:
                try:
                    ps_id_elem = product.find("id")
                    ref_elem = product.find("reference")
                    name_elem = product.find(f".//name/language[@id='{LANG_ID}']")

                    if ps_id_elem is None:
                        continue

                    ps_id_val = int(ps_id_elem.text)
                    odoo_template = None

                    # Match by internal reference
                    ref_text = (
                        ref_elem.text.strip()
                        if ref_elem is not None and ref_elem.text
                        else ""
                    )
                    if ref_text:
                        odoo_template = self.env['product.template'].search(
                            [('default_code', '=', ref_text)], limit=1
                        )
                        if not odoo_template:
                            variant = self.env['product.product'].search(
                                [('default_code', '=', ref_text)], limit=1
                            )
                            if variant:
                                odoo_template = variant.product_tmpl_id

                    # Match by name
                    if not odoo_template and name_elem is not None and name_elem.text:
                        name_text = name_elem.text.strip()
                        if name_text:
                            odoo_template = self.env['product.template'].search(
                                [('name', '=ilike', name_text)], limit=1
                            )

                    # Match by barcode
                    if not odoo_template:
                        ean_elem = product.find("ean13")
                        ean_text = (
                            ean_elem.text.strip()
                            if ean_elem is not None and ean_elem.text
                            else ""
                        )
                        if ean_text:
                            odoo_template = self.env['product.template'].search(
                                [('barcode', '=', ean_text)], limit=1
                            )

                    # Update product.template with PrestaShop ID
                    if odoo_template:
                        if odoo_template.id_prestashop != ps_id_val:
                            odoo_template.write({'id_prestashop': ps_id_val})
                            _logger.info(
                                f"[PS SYNC] Linked template '{odoo_template.name}' "
                                f"→ PS ID {ps_id_val}"
                            )
                        result['products_linked'] += 1

                except Exception as e:
                    _logger.error(f"[PS SYNC] Error processing PS product: {e}")
                    result['errors'] += 1

        except Exception as e:
            _logger.error(f"[PS SYNC] Error fetching PrestaShop products: {e}")
            result['errors'] += 1

        # ── 2. Sync combination/variant IDs (product.product) ──────────
        _logger.info("[PS SYNC] Fetching combinations from PrestaShop...")

        try:
            resp = requests.get(
                f"{PRESTASHOP_URL}/combinations",
                auth=AUTH,
                params={"display": "full", "limit": "10000"},
                timeout=120,
            )
            if resp.status_code != 200:
                _logger.error(
                    f"[PS SYNC] Failed to fetch combinations: HTTP {resp.status_code}"
                )
                result['errors'] += 1
                return result

            root = ET.fromstring(resp.content)
            ps_combinations = root.findall(".//combination")
            result['variants_total_ps'] = len(ps_combinations)

            _logger.info(
                f"[PS SYNC] Found {len(ps_combinations)} combinations in PrestaShop"
            )

            for combo in ps_combinations:
                try:
                    combo_id_elem = combo.find("id")
                    combo_ref_elem = combo.find("reference")
                    combo_ean_elem = combo.find("ean13")

                    if combo_id_elem is None:
                        continue

                    combo_id_val = int(combo_id_elem.text)
                    odoo_variant = None

                    # Match variant by reference (default_code)
                    combo_ref = (
                        combo_ref_elem.text.strip()
                        if combo_ref_elem is not None and combo_ref_elem.text
                        else ""
                    )
                    if combo_ref:
                        odoo_variant = self.env['product.product'].search(
                            [('default_code', '=', combo_ref)], limit=1
                        )

                    # Match variant by barcode
                    if not odoo_variant:
                        combo_ean = (
                            combo_ean_elem.text.strip()
                            if combo_ean_elem is not None and combo_ean_elem.text
                            else ""
                        )
                        if combo_ean:
                            odoo_variant = self.env['product.product'].search(
                                [('barcode', '=', combo_ean)], limit=1
                            )

                    # Update product.product with PrestaShop variant ID
                    if odoo_variant:
                        if odoo_variant.id_prestashop_variant != combo_id_val:
                            odoo_variant.write({'id_prestashop_variant': combo_id_val})
                            _logger.info(
                                f"[PS SYNC] Linked variant '{odoo_variant.display_name}' "
                                f"(ref={combo_ref}) → PS Combination ID {combo_id_val}"
                            )
                        result['variants_linked'] += 1
                    else:
                        _logger.debug(
                            f"[PS SYNC] No Odoo variant for PS combination "
                            f"ID={combo_id_val} ref='{combo_ref}'"
                        )

                except Exception as e:
                    _logger.error(f"[PS SYNC] Error processing PS combination: {e}")
                    result['errors'] += 1

        except Exception as e:
            _logger.error(f"[PS SYNC] Error fetching PrestaShop combinations: {e}")
            result['errors'] += 1

        _logger.info(
            f"[PS SYNC] Products: {result['products_linked']} linked / "
            f"{result['products_total_ps']} total | "
            f"Variants: {result['variants_linked']} linked / "
            f"{result['variants_total_ps']} total | "
            f"Errors: {result['errors']}"
        )
        return result

    # ─────────────────────────────────────────────
    # CATEGORY HELPERS
    # ─────────────────────────────────────────────

    @api.model
    def _sync_category_hierarchy(self, odoo_category, result):
        """
        Walk the full hierarchy of a category from root to leaf,
        creating each level in PrestaShop with correct parent.
        """
        hierarchy = []
        current = odoo_category
        while current and current.name not in ['All', 'All / Saleable']:
            hierarchy.insert(0, current)
            current = current.parent_id

        if not hierarchy:
            return

        parent_ps_id = 2  # Home category in PrestaShop
        for cat in hierarchy:
            ps_id, created = self._get_or_create_category(cat.name, parent_ps_id)
            if ps_id:
                if created:
                    result['categories_created'] += 1
                else:
                    result['categories_existing'] += 1
                parent_ps_id = ps_id
            else:
                result['errors'] += 1
                break

    @api.model
    def _get_or_create_category(self, category_name, parent_id=2):
        """
        Search for category in PrestaShop by name.
        Returns (ps_id, created) where created=True if newly created.
        """
        if not category_name:
            return 2, False
        try:
            resp = requests.get(
                f"{PRESTASHOP_URL}/categories",
                auth=AUTH,
                params={"filter[name]": category_name, "display": "full"},
                timeout=30,
            )
            if resp.status_code == 200:
                root = ET.fromstring(resp.content)
                for cat in root.findall(".//category"):
                    name_elem = cat.find(f".//name/language[@id='{LANG_ID}']")
                    cat_id = cat.find("id")
                    if (
                        name_elem is not None
                        and cat_id is not None
                        and name_elem.text == category_name
                    ):
                        return int(cat_id.text), False

            ps_id = self._create_category(category_name, parent_id)
            if ps_id:
                return ps_id, True
            return None, False

        except Exception as e:
            _logger.error(f"[PS] Error with category '{category_name}': {e}")
            return None, False

    @api.model
    def _create_category(self, category_name, parent_id=2):
        """Create a new category in PrestaShop."""
        link_rewrite = (
            re.sub(r'[^a-z0-9\-]', '',
                   category_name.lower().replace(" ", "-").replace("/", "-"))
            or "category"
        )
        xml_data = f"""<?xml version="1.0" encoding="UTF-8"?>
<prestashop xmlns:xlink="http://www.w3.org/1999/xlink">
  <category>
    <id_parent><![CDATA[{parent_id}]]></id_parent>
    <active><![CDATA[1]]></active>
    <name>
      <language id="{LANG_ID}"><![CDATA[{category_name}]]></language>
    </name>
    <link_rewrite>
      <language id="{LANG_ID}"><![CDATA[{link_rewrite}]]></language>
    </link_rewrite>
    <description>
      <language id="{LANG_ID}"><![CDATA[{category_name}]]></language>
    </description>
  </category>
</prestashop>"""
        try:
            resp = requests.post(
                f"{PRESTASHOP_URL}/categories",
                auth=AUTH, headers=HEADERS,
                data=xml_data.encode("utf-8"), timeout=30,
            )
            if resp.status_code in [200, 201]:
                root = ET.fromstring(resp.content)
                cat_id = root.find(".//category/id")
                if cat_id is not None:
                    _logger.info(
                        f"[PS] Category '{category_name}' created: ID={cat_id.text}"
                    )
                    return int(cat_id.text)
            else:
                _logger.error(
                    f"[PS] Failed to create category '{category_name}': "
                    f"{resp.text[:200]}"
                )
        except Exception as e:
            _logger.error(f"[PS] Exception creating category '{category_name}': {e}")
        return None

    # ─────────────────────────────────────────────
    # ATTRIBUTE HELPERS
    # ─────────────────────────────────────────────

    @api.model
    def _get_or_create_attribute(self, attribute_name):
        """
        Search for attribute group in PrestaShop by name.
        Returns (ps_id, created).
        """
        try:
            resp = requests.get(
                f"{PRESTASHOP_URL}/product_options",
                auth=AUTH,
                params={"display": "full"},
                timeout=30,
            )
            if resp.status_code == 200:
                root = ET.fromstring(resp.content)
                for opt in root.findall(".//product_option"):
                    name_elem = opt.find(f".//name/language[@id='{LANG_ID}']")
                    opt_id = opt.find("id")
                    if (
                        name_elem is not None
                        and opt_id is not None
                        and name_elem.text.strip().lower()
                        == attribute_name.strip().lower()
                    ):
                        return int(opt_id.text), False

            ps_id = self._create_attribute(attribute_name)
            if ps_id:
                return ps_id, True
            return None, False

        except Exception as e:
            _logger.error(f"[PS] Error with attribute '{attribute_name}': {e}")
            return None, False

    @api.model
    def _create_attribute(self, attribute_name):
        """Create a new attribute group in PrestaShop."""
        xml_data = f"""<?xml version="1.0" encoding="UTF-8"?>
<prestashop xmlns:xlink="http://www.w3.org/1999/xlink">
  <product_option>
    <group_type>select</group_type>
    <name>
      <language id="{LANG_ID}"><![CDATA[{attribute_name}]]></language>
    </name>
    <public_name>
      <language id="{LANG_ID}"><![CDATA[{attribute_name}]]></language>
    </public_name>
  </product_option>
</prestashop>"""
        try:
            resp = requests.post(
                f"{PRESTASHOP_URL}/product_options",
                auth=AUTH, headers=HEADERS,
                data=xml_data.encode("utf-8"), timeout=30,
            )
            if resp.status_code in [200, 201]:
                root = ET.fromstring(resp.content)
                opt_id = root.find(".//product_option/id")
                if opt_id is not None:
                    _logger.info(
                        f"[PS] Attribute '{attribute_name}' created: ID={opt_id.text}"
                    )
                    return int(opt_id.text)
            else:
                _logger.error(
                    f"[PS] Failed to create attribute '{attribute_name}': "
                    f"{resp.text[:200]}"
                )
        except Exception as e:
            _logger.error(
                f"[PS] Exception creating attribute '{attribute_name}': {e}"
            )
        return None

    @api.model
    def _get_or_create_attribute_value(self, attribute_group_id, value_name):
        """
        Search for attribute value in PrestaShop.
        Returns (ps_id, created).
        """
        try:
            resp = requests.get(
                f"{PRESTASHOP_URL}/product_option_values",
                auth=AUTH,
                params={
                    "filter[id_attribute_group]": attribute_group_id,
                    "display": "full",
                },
                timeout=30,
            )
            if resp.status_code == 200:
                root = ET.fromstring(resp.content)
                for val in root.findall(".//product_option_value"):
                    name_elem = val.find(f".//name/language[@id='{LANG_ID}']")
                    val_id = val.find("id")
                    if (
                        name_elem is not None
                        and val_id is not None
                        and name_elem.text.strip().lower()
                        == value_name.strip().lower()
                    ):
                        return int(val_id.text), False

            ps_id = self._create_attribute_value(attribute_group_id, value_name)
            if ps_id:
                return ps_id, True
            return None, False

        except Exception as e:
            _logger.error(f"[PS] Error with attribute value '{value_name}': {e}")
            return None, False

    @api.model
    def _create_attribute_value(self, attribute_group_id, value_name):
        """Create a new attribute value in PrestaShop."""
        xml_data = f"""<?xml version="1.0" encoding="UTF-8"?>
<prestashop xmlns:xlink="http://www.w3.org/1999/xlink">
  <product_option_value>
    <id_attribute_group><![CDATA[{attribute_group_id}]]></id_attribute_group>
    <name>
      <language id="{LANG_ID}"><![CDATA[{value_name}]]></language>
    </name>
  </product_option_value>
</prestashop>"""
        try:
            resp = requests.post(
                f"{PRESTASHOP_URL}/product_option_values",
                auth=AUTH, headers=HEADERS,
                data=xml_data.encode("utf-8"), timeout=30,
            )
            if resp.status_code in [200, 201]:
                root = ET.fromstring(resp.content)
                val_id = root.find(".//product_option_value/id")
                if val_id is not None:
                    _logger.info(
                        f"[PS] Attribute value '{value_name}' created: ID={val_id.text}"
                    )
                    return int(val_id.text)
            else:
                _logger.error(
                    f"[PS] Failed to create attribute value '{value_name}': "
                    f"{resp.text[:200]}"
                )
        except Exception as e:
            _logger.error(
                f"[PS] Exception creating attribute value '{value_name}': {e}"
            )
        return None