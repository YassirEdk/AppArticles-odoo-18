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

    def action_export_to_prestashop(self):
        """
        Export selected product templates to PrestaShop.
        Skips products already exported (id_prestashop > 0).
        Uses background queue jobs.
        """
        from odoo.exceptions import UserError
        if not self:
            raise UserError("No product selected.")

        # ── Auto-export missing categories and attributes first ───────────────
        result = {'categories_created': 0, 'attributes_created': 0,
                  'values_created': 0, 'errors': 0}
        sync = self.env['prestashop.sync'].create({})
        sync._export_categories(result)
        sync._export_attributes(result)
        _logger.info(
            f"[PS EXPORT] Pre-export sync: "
            f"{result['categories_created']} categories, "
            f"{result['attributes_created']} attributes, "
            f"{result['values_created']} values exported to PS"
        )
        # ─────────────────────────────────────────────────────────────────────

        BATCH_SIZE = 30
        products_to_export = []
        skipped_count = 0

        for product in self:
            if product.id_prestashop and product.id_prestashop != 0:
                skipped_count += 1
                _logger.info(
                    f"[PS EXPORT] Skipped: {product.name} "
                    f"(already exported as PS product {product.id_prestashop})"
                )
                continue
            if not product.x_studio_item_id:
                _logger.warning(
                    f"[PS EXPORT] Skipped: {product.name} (missing reference)"
                )
                skipped_count += 1
                continue
            products_to_export.append(product)

        if not products_to_export:
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': 'No Products to Export',
                    'message': f'{skipped_count} already exported (skipped).',
                    'type': 'warning',
                    'sticky': False,
                }
            }

        total_products = len(products_to_export)
        total_batches  = (total_products + BATCH_SIZE - 1) // BATCH_SIZE
        _logger.info(
            f"[PS EXPORT] Creating {total_batches} jobs "
            f"for {total_products} products"
        )

        for i in range(0, total_products, BATCH_SIZE):
            batch     = products_to_export[i:i + BATCH_SIZE]
            batch_ids = [p.id for p in batch]
            self.with_delay(
                description=(
                    f"Export PrestaShop Products "
                    f"(Batch {(i // BATCH_SIZE) + 1}/{total_batches})"
                )
            )._job_export_products_batch(batch_ids)

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'Export Started!',
                'message': (
                    f'{total_products} products queued for export '
                    f'in {total_batches} batch(es). '
                    f'Check Queue Jobs menu for progress.'
                ),
                'type': 'success',
                'sticky': True,
            }
        }

    def _job_export_products_batch(self, product_ids):
        """Background job: export a batch of product templates to PS."""
        products = self.browse(product_ids)
        if not products:
            return

        _logger.info(
            f"[PS EXPORT] Starting export of {len(products)} products..."
        )
        success_count = 0
        failed_count  = 0

        for product in products:
            try:
                product_xml = self._prepare_product_xml(product)
                if not product_xml:
                    _logger.error(
                        f"[PS EXPORT] Failed to prepare XML for {product.name}"
                    )
                    failed_count += 1
                    continue

                xml_data = f"""<?xml version="1.0" encoding="UTF-8"?>
<prestashop xmlns:xlink="http://www.w3.org/1999/xlink">
{product_xml}
</prestashop>"""

                response = requests.post(
                    f"{PRESTASHOP_URL}/products",
                    auth=AUTH,
                    headers=HEADERS,
                    data=xml_data.encode('utf-8'),
                    timeout=60,
                )

                if response.status_code in [200, 201]:
                    root = ET.fromstring(response.content)
                    product_elem = root.find('.//product')
                    if product_elem is not None:
                        ps_id_elem = product_elem.find('id')
                        if ps_id_elem is not None:
                            ps_id = int(ps_id_elem.text)
                            product.write({'id_prestashop': ps_id})
                            success_count += 1
                            _logger.info(
                                f"[PS EXPORT] Exported {product.name} "
                                f"→ PS ID: {ps_id}"
                            )
                            try:
                                self._upload_product_images(product, ps_id)
                            except Exception as img_err:
                                _logger.warning(
                                    f"[PS EXPORT] Image upload failed for "
                                    f"{product.name}: {img_err}"
                                )
                else:
                    failed_count += 1
                    _logger.error(
                        f"[PS EXPORT] Failed {product.name}: "
                        f"{response.status_code} - {response.text[:300]}"
                    )

            except Exception as e:
                failed_count += 1
                _logger.error(
                    f"[PS EXPORT] Exception for {product.name}: {str(e)}"
                )

        _logger.info(
            f"[PS EXPORT] Batch done — "
            f"Success: {success_count}, Failed: {failed_count}"
        )

    def _prepare_product_xml(self, product):
        """Build the PS product XML fragment for a product template."""
        try:
            # ── Category ──────────────────────────────────────────────
            category_ids = [2]  # Default: Home
            if product.categ_id and product.categ_id.id_prestashop:
                category_ids = [product.categ_id.id_prestashop]

            default_category = category_ids[0]
            categories_xml = '\n            '.join([
                f'<category><id><![CDATA[{cat_id}]]></id></category>'
                for cat_id in category_ids
            ])

            # ── Manufacturer ───────────────────────────────────────────
            manufacturer_id = 0
            if hasattr(product, 'x_studio_marque') and product.x_studio_marque:
                manufacturer_id = self._get_or_create_ps_manufacturer(
                    product.x_studio_marque
                )

            manufacturer_xml = (
                f'<id_manufacturer><![CDATA[{manufacturer_id}]]></id_manufacturer>'
            )

            # ── Reference ─────────────────────────────────────────────
            ref = ''
            if hasattr(product, 'x_studio_item_id') and product.x_studio_item_id:
                ref = product.x_studio_item_id

            link_rewrite = re.sub(r'[^a-z0-9-]', '-',
                                  product.name.lower()).strip('-') or 'product'

            return f"""  <product>
    <id_category_default><![CDATA[{default_category}]]></id_category_default>
    {manufacturer_xml}
    <active><![CDATA[1]]></active>
    <state><![CDATA[1]]></state>
    <reference><![CDATA[{ref}]]></reference>
    <ean13><![CDATA[]]></ean13>
    <price><![CDATA[{product.list_price:.2f}]]></price>
    <minimal_quantity><![CDATA[1]]></minimal_quantity>
    <available_for_order><![CDATA[1]]></available_for_order>
    <show_price><![CDATA[1]]></show_price>
    <condition><![CDATA[new]]></condition>
    <name>
      <language id="{LANG_ID}"><![CDATA[{product.name}]]></language>
    </name>
    <link_rewrite>
      <language id="{LANG_ID}"><![CDATA[{link_rewrite}]]></language>
    </link_rewrite>
    <description_short>
      <language id="{LANG_ID}"><![CDATA[{product.description_sale or ''}]]></language>
    </description_short>
    <description>
      <language id="{LANG_ID}"><![CDATA[{product.description_sale or ''}]]></language>
    </description>
    <associations>
      <categories>
        {categories_xml}
      </categories>
    </associations>
  </product>"""
        except Exception as e:
            _logger.error(
                f"[PS EXPORT] Error preparing XML for {product.name}: {e}"
            )
            return None

    def _get_or_create_ps_manufacturer(self, name):
        """Get or create a PS manufacturer by name. Returns PS ID."""
        try:
            resp = requests.get(
                f"{PRESTASHOP_URL}/manufacturers",
                auth=AUTH,
                params={'filter[name]': name, 'display': 'full'},
                timeout=30,
            )
            if resp.status_code == 200:
                root = ET.fromstring(resp.content)
                for m in root.findall('.//manufacturer'):
                    name_elem = m.find('name')
                    id_elem   = m.find('id')
                    if (name_elem is not None and id_elem is not None
                            and name_elem.text == name):
                        return int(id_elem.text)

            # Create manufacturer
            xml_data = f"""<?xml version="1.0" encoding="UTF-8"?>
<prestashop xmlns:xlink="http://www.w3.org/1999/xlink">
  <manufacturer>
    <active><![CDATA[1]]></active>
    <name><![CDATA[{name}]]></name>
  </manufacturer>
</prestashop>"""
            resp = requests.post(
                f"{PRESTASHOP_URL}/manufacturers",
                auth=AUTH, headers=HEADERS,
                data=xml_data.encode('utf-8'), timeout=30,
            )
            if resp.status_code in [200, 201]:
                root = ET.fromstring(resp.content)
                id_elem = root.find('.//manufacturer/id')
                if id_elem is not None:
                    return int(id_elem.text)
        except Exception as e:
            _logger.error(f"[PS EXPORT] Manufacturer error '{name}': {e}")
        return 0

    def _upload_product_images(self, product, ps_product_id):
        """Upload product template images from x_studio_image1 to PS."""
        image_field = getattr(product, 'x_studio_image1', None)
        if not image_field:
            return

        image_urls = [
            url.strip()
            for url in image_field.split(';')
            if url.strip()
        ]
        if not image_urls:
            return

        for idx, image_url in enumerate(image_urls, 1):
            try:
                response = requests.get(image_url, timeout=30)
                if response.status_code != 200:
                    _logger.error(
                        f"[PS IMG] Failed to download image {idx} "
                        f"for {product.name}: {image_url}"
                    )
                    continue

                files = {
                    'image': (
                        f'product_{ps_product_id}_{idx}.jpg',
                        response.content,
                        'image/jpeg',
                    )
                }
                upload_resp = requests.post(
                    f"{PRESTASHOP_URL}/images/products/{ps_product_id}",
                    auth=AUTH,
                    files=files,
                    timeout=60,
                )
                if upload_resp.status_code in [200, 201]:
                    _logger.info(
                        f"[PS IMG] Image {idx} uploaded for "
                        f"{product.name} (PS ID: {ps_product_id})"
                    )
                else:
                    _logger.error(
                        f"[PS IMG] Image {idx} upload failed for "
                        f"{product.name}: {upload_resp.status_code}"
                    )
            except Exception as e:
                _logger.error(
                    f"[PS IMG] Error uploading image {idx} "
                    f"for {product.name}: {str(e)}"
                )

    def action_delete_product_prestashop(self):
        """Delete selected products from both PrestaShop and Odoo."""
        from odoo.exceptions import UserError
        if not self:
            raise UserError("No product selected.")

        success_products = []
        failed_products  = []

        for product in self:
            product_name = product.display_name

            if not product.id_prestashop:
                _logger.warning(
                    f"[PS DELETE] {product_name} has no PS ID, skipping"
                )
                failed_products.append(product_name)
                continue

            try:
                resp = requests.delete(
                    f"{PRESTASHOP_URL}/products/{product.id_prestashop}",
                    auth=AUTH,
                    timeout=60,
                )
                if resp.status_code in [200, 204, 404]:
                    success_products.append(product_name)
                    product.unlink()
                else:
                    failed_products.append(product_name)
                    _logger.error(
                        f"[PS DELETE] Failed to delete PS product "
                        f"{product.id_prestashop}: "
                        f"{resp.status_code} - {resp.text[:200]}"
                    )
            except Exception as e:
                failed_products.append(product_name)
                _logger.error(
                    f"[PS DELETE] Exception deleting {product_name}: {e}"
                )

        parts = []
        if success_products:
            parts.append(
                f"Deleted ({len(success_products)}): "
                f"{', '.join(success_products[:5])}"
            )
        if failed_products:
            parts.append(
                f"Failed ({len(failed_products)}): "
                f"{', '.join(failed_products[:5])}"
            )

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'Deletion Summary',
                'message': '\n'.join(parts) if parts else 'Nothing deleted.',
                'type': 'success' if not failed_products else 'warning',
                'sticky': False,
            }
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
        """
        Queue background jobs to sync stock for selected variants.
        Batches variants and uses queue_job for async processing.
        """
        BATCH_SIZE = 50
        variants_to_sync = self.filtered(
            lambda v: v.id_prestashop_variant and v.id_prestashop_variant > 0
        )

        if not variants_to_sync:
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': 'Aucune variante',
                    'message': 'Aucune variante avec un ID PrestaShop trouvée.',
                    'type': 'warning',
                    'sticky': False,
                },
            }

        total    = len(variants_to_sync)
        batches  = (total + BATCH_SIZE - 1) // BATCH_SIZE
        ids_list = variants_to_sync.ids

        for i in range(0, total, BATCH_SIZE):
            batch_ids   = ids_list[i:i + BATCH_SIZE]
            batch_num   = (i // BATCH_SIZE) + 1
            self.with_delay(
                description=f"Sync Stock PS (Batch {batch_num}/{batches})"
            )._job_sync_stock_batch(batch_ids)

        _logger.info(
            f"[PS STOCK] Queued {batches} batch(es) for {total} variants."
        )

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'Sync Stock Started!',
                'message': (
                    f'{total} variante(s) en attente dans {batches} job(s). '
                    f'Vérifiez Queue Jobs pour le suivi.'
                ),
                'type': 'success',
                'sticky': True,
            },
        }

    def _job_sync_stock_batch(self, variant_ids):
        """
        Background job: sync stock for a batch of variants to PrestaShop.
        """
        variants = self.browse(variant_ids)
        if not variants:
            return

        _logger.info(
            f"[PS STOCK] Syncing batch of {len(variants)} variants..."
        )
        success_count = 0
        failed_count  = 0

        for variant in variants:
            if not variant.id_prestashop_variant:
                continue
            try:
                qty = variant.qty_available
                self._push_stock_to_prestashop(
                    variant.product_tmpl_id.id_prestashop,
                    variant.id_prestashop_variant,
                    qty,
                )
                success_count += 1
            except Exception as e:
                failed_count += 1
                _logger.error(
                    f"[PS STOCK] Error syncing '{variant.display_name}': {e}"
                )

        _logger.info(
            f"[PS STOCK] Batch done — "
            f"Success: {success_count}, Failed: {failed_count}"
        )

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
        # Read id_shop from PS record — echo it back exactly as-is
        # PS rejects PUT if id_shop doesn't match the stored record
        id_shop          = _text(stock_elem, "id_shop", "0")
        id_warehouse     = _text(stock_elem, "id_warehouse", "0")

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
        """
        Cron job: queue stock sync jobs for all variants linked to PS.
        Uses queue_job batches instead of running synchronously.
        """
        BATCH_SIZE = 50
        variants = self.search([('id_prestashop_variant', '>', 0)])

        if not variants:
            _logger.info("[PS STOCK CRON] No variants to sync.")
            return

        total    = len(variants)
        batches  = (total + BATCH_SIZE - 1) // BATCH_SIZE
        ids_list = variants.ids

        _logger.info(
            f"[PS STOCK CRON] Queuing {batches} batch(es) "
            f"for {total} variants..."
        )

        for i in range(0, total, BATCH_SIZE):
            batch_ids = ids_list[i:i + BATCH_SIZE]
            batch_num = (i // BATCH_SIZE) + 1
            self.with_delay(
                description=f"Cron Sync Stock PS (Batch {batch_num}/{batches})"
            )._job_sync_stock_batch(batch_ids)

        _logger.info(
            f"[PS STOCK CRON] All {batches} batch(es) queued."
        )

    def action_import_combinations_from_prestashop(self):
        """
        For selected variants: fetch their matching PS combinations
        and write back id_prestashop_variant.
        Use this when combinations already exist in PS but Odoo has id=0.
        """
        from odoo.exceptions import UserError
        if not self:
            raise UserError("No variant selected.")

        sync   = self.env['prestashop.sync'].create({})
        result = {'variants_created': 0, 'variants_existing': 0, 'errors': 0}

        templates = self.mapped('product_tmpl_id').filtered(
            lambda t: t.id_prestashop > 0
        )

        for tmpl in templates:
            sync._import_combinations(tmpl.id_prestashop, tmpl, result)

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'Import Combinations Done',
                'message': (
                    f"Linked: {result['variants_existing']} | "
                    f"Skipped: {result['variants_created']} | "
                    f"Errors: {result['errors']}"
                ),
                'type': 'success',
                'sticky': False,
            }
        }


    def action_export_combination_to_prestashop(self):
        """
        Export selected variants as PS combinations.
        - Checks PS attribute IDs exist (auto-exports if missing)
        - Creates combination in PS via POST /combinations
        - Writes back the new PS combination ID to id_prestashop_variant
        - Skips variants already exported (id_prestashop_variant > 0)
        """
        from odoo.exceptions import UserError

        if not self:
            raise UserError("No variant selected.")

        # ── Auto-export missing categories and attributes first ───────────────
        result = {'categories_created': 0, 'attributes_created': 0,
                  'values_created': 0, 'errors': 0}
        sync = self.env['prestashop.sync'].create({})
        sync._export_categories(result)
        sync._export_attributes(result)
        _logger.info(
            f"[PS COMBO] Pre-export sync: "
            f"{result['categories_created']} categories, "
            f"{result['attributes_created']} attributes, "
            f"{result['values_created']} values exported to PS"
        )
        # ─────────────────────────────────────────────────────────────────────

        BATCH_SIZE = 30
        variants_to_export = []
        skipped_count = 0

        for variant in self:
            if variant.id_prestashop_variant and variant.id_prestashop_variant != 0:
                skipped_count += 1
                _logger.info(
                    f"[PS COMBO] Skipped: {variant.display_name} "
                    f"(already exported as PS combination "
                    f"{variant.id_prestashop_variant})"
                )
                continue
            if not variant.product_tmpl_id.id_prestashop:
                _logger.warning(
                    f"[PS COMBO] Skipped: {variant.display_name} "
                    f"(missing template id_prestashop)"
                )
                skipped_count += 1
                continue
            if not variant.product_template_attribute_value_ids:
                _logger.warning(
                    f"[PS COMBO] Skipped: {variant.display_name} "
                    f"(no attributes)"
                )
                skipped_count += 1
                continue
            variants_to_export.append(variant)

        if not variants_to_export:
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': 'No Variants to Export',
                    'message': f'{skipped_count} variants skipped.',
                    'type': 'warning',
                    'sticky': False,
                }
            }

        total_variants = len(variants_to_export)
        total_batches = (total_variants + BATCH_SIZE - 1) // BATCH_SIZE
        _logger.info(
            f"[PS COMBO] Creating {total_batches} background jobs "
            f"for {total_variants} variants"
        )

        for i in range(0, total_variants, BATCH_SIZE):
            batch = variants_to_export[i:i + BATCH_SIZE]
            batch_ids = [v.id for v in batch]
            self.with_delay(
                description=(
                    f"Export PS Combinations "
                    f"(Batch {(i // BATCH_SIZE) + 1}/{total_batches})"
                )
            )._job_export_combinations_batch(batch_ids)

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'Export Started!',
                'message': (
                    f'{total_variants} variants queued for export '
                    f'in {total_batches} batch(es). '
                    f'Check Queue Jobs menu for progress.'
                ),
                'type': 'success',
                'sticky': True,
            }
        }

    def _job_export_combinations_batch(self, variant_ids):
        """
        Background job: export a batch of variants as PS combinations.
        Writes back id_prestashop_variant = PS combination ID after success.
        """
        variants = self.browse(variant_ids)
        if not variants:
            return

        _logger.info(
            f"[PS COMBO] Exporting batch of {len(variants)} combinations..."
        )
        success_count = 0
        failed_count = 0

        for variant in variants:
            try:
                # ── Guard: parent product must be in PS first ─────────────
                if not variant.product_tmpl_id.id_prestashop:
                    _logger.warning(
                        f"[PS COMBO] Skipped {variant.display_name}: "
                        f"parent product '{variant.product_tmpl_id.name}' "
                        f"not yet exported to PrestaShop"
                    )
                    failed_count += 1
                    continue

                # ── Ensure PS attributes exist ────────────────────────────
                option_value_ids = []
                skip = False

                for attr_val in variant.product_template_attribute_value_ids:
                    attr = attr_val.attribute_id
                    val  = attr_val.product_attribute_value_id

                    # Auto-export attribute if missing from PS
                    if not attr.id_prestashop:
                        ps_attr_id = self._create_ps_attribute_for_variant(attr.name)
                        if not ps_attr_id:
                            _logger.error(
                                f"[PS COMBO] Cannot create PS attribute "
                                f"'{attr.name}' for {variant.display_name}"
                            )
                            skip = True
                            break
                        attr.write({'id_prestashop': ps_attr_id})

                    # Auto-export attribute value if missing from PS
                    if not val.id_prestashop:
                        ps_val_id = self._create_ps_attribute_value_for_variant(
                            val.name, attr.id_prestashop
                        )
                        if not ps_val_id:
                            _logger.error(
                                f"[PS COMBO] Cannot create PS attribute value "
                                f"'{val.name}' for {variant.display_name}"
                            )
                            skip = True
                            break
                        val.write({'id_prestashop': ps_val_id})

                    option_value_ids.append(val.id_prestashop)

                if skip or not option_value_ids:
                    failed_count += 1
                    continue

                # ── Build combination XML ─────────────────────────────────
                option_values_xml = '\n        '.join([
                    f'<product_option_value><id><![CDATA[{vid}]]></id></product_option_value>'
                    for vid in option_value_ids
                ])

                price_diff = variant.lst_price - variant.product_tmpl_id.list_price
                ref = variant.default_code or ''

                xml_data = f"""<?xml version="1.0" encoding="UTF-8"?>
<prestashop xmlns:xlink="http://www.w3.org/1999/xlink">
  <combination>
    <id_product><![CDATA[{variant.product_tmpl_id.id_prestashop}]]></id_product>
    <reference><![CDATA[{ref}]]></reference>
    <ean13><![CDATA[]]></ean13>
    <price><![CDATA[{price_diff:.2f}]]></price>
    <minimal_quantity><![CDATA[1]]></minimal_quantity>
    <associations>
      <product_option_values>
        {option_values_xml}
      </product_option_values>
    </associations>
  </combination>
</prestashop>"""

                # ── POST to PrestaShop ────────────────────────────────────
                response = requests.post(
                    f"{PRESTASHOP_URL}/combinations",
                    auth=AUTH,
                    headers=HEADERS,
                    data=xml_data.encode('utf-8'),
                    timeout=60,
                )

                if response.status_code in [200, 201]:
                    root = ET.fromstring(response.content)
                    ps_combo_id_elem = root.find('.//combination/id')

                    if ps_combo_id_elem is not None:
                        ps_combo_id = int(ps_combo_id_elem.text)
                        # ── Write back the PS combination ID ─────────────
                        variant.write({'id_prestashop_variant': ps_combo_id})
                        success_count += 1
                        _logger.info(
                            f"[PS COMBO] Exported {variant.display_name} "
                            f"-> PS combination ID: {ps_combo_id}"
                        )
                        # ── Fix id_shop=0 on auto-created stock_available ─
                        # PS creates stock_available with id_shop=0 via API
                        # which makes stock invisible on the frontend.
                        # We immediately fix it to id_shop=1.
                        try:
                            resp_fix = requests.get(
                                f"{PRESTASHOP_URL}/stock_availables",
                                auth=AUTH,
                                params={
                                    "filter[id_product_attribute]": ps_combo_id,
                                    "display": "full",
                                },
                                timeout=30,
                            )
                            if resp_fix.status_code == 200:
                                root_fix = ET.fromstring(resp_fix.content)
                                stock_records = root_fix.findall(".//stock_available")
                                if stock_records:
                                    for se in stock_records:
                                        sid_elem = se.find("id")
                                        if sid_elem is None:
                                            continue
                                        sid = sid_elem.text
                                        def _t(e, tag, d="0"):
                                            el = e.find(tag)
                                            return (el.text or d) if el is not None else d
                                        fix_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<prestashop xmlns:xlink="http://www.w3.org/1999/xlink">
  <stock_available>
    <id>{sid}</id>
    <id_product>{variant.product_tmpl_id.id_prestashop}</id_product>
    <id_product_attribute>{ps_combo_id}</id_product_attribute>
    <id_shop>1</id_shop>
    <id_warehouse>{_t(se, 'id_warehouse', '0')}</id_warehouse>
    <quantity>0</quantity>
    <depends_on_stock>{_t(se, 'depends_on_stock', '0')}</depends_on_stock>
    <out_of_stock>{_t(se, 'out_of_stock', '2')}</out_of_stock>
  </stock_available>
</prestashop>"""
                                        fix_resp = requests.put(
                                            f"{PRESTASHOP_URL}/stock_availables/{sid}",
                                            auth=AUTH,
                                            headers=HEADERS,
                                            data=fix_xml.encode('utf-8'),
                                            timeout=30,
                                        )
                                        if fix_resp.status_code in [200, 201]:
                                            _logger.info(
                                                f"[PS COMBO] Fixed id_shop=1 for "
                                                f"stock_available/{sid} "
                                                f"(combination {ps_combo_id})"
                                            )
                                        else:
                                            _logger.warning(
                                                f"[PS COMBO] Could not fix id_shop "
                                                f"for stock_available/{sid}: "
                                                f"{fix_resp.text[:200]}"
                                            )
                                else:
                                    # PrestaShop did not automatically create a stock_available record for this combination.
                                    create_xml = f"""<?xml version=\"1.0\" encoding=\"UTF-8\"?>
<prestashop xmlns:xlink=\"http://www.w3.org/1999/xlink\">
  <stock_available>
    <id_product>{variant.product_tmpl_id.id_prestashop}</id_product>
    <id_product_attribute>{ps_combo_id}</id_product_attribute>
    <id_shop>1</id_shop>
    <id_warehouse>0</id_warehouse>
    <quantity>{int(variant.qty_available)}</quantity>
    <depends_on_stock>0</depends_on_stock>
    <out_of_stock>2</out_of_stock>
  </stock_available>
</prestashop>"""
                                    create_resp = requests.post(
                                        f"{PRESTASHOP_URL}/stock_availables",
                                        auth=AUTH,
                                        headers=HEADERS,
                                        data=create_xml.encode('utf-8'),
                                        timeout=30,
                                    )
                                    if create_resp.status_code in [200, 201]:
                                        _logger.info(
                                            f"[PS COMBO] Created stock_available for "
                                            f"combination {ps_combo_id} with qty={int(variant.qty_available)}"
                                        )
                                    else:
                                        _logger.warning(
                                            f"[PS COMBO] Could not create stock_available "
                                            f"for combination {ps_combo_id}: "
                                            f"{create_resp.status_code} - {create_resp.text[:200]}"
                                        )
                        except Exception as fix_err:
                            _logger.warning(
                                f"[PS COMBO] id_shop fix error for "
                                f"combination {ps_combo_id}: {fix_err}"
                            )
                    else:
                        failed_count += 1
                        _logger.error(
                            f"[PS COMBO] No ID in response for "
                            f"{variant.display_name}"
                        )
                else:
                    failed_count += 1
                    _logger.error(
                        f"[PS COMBO] Failed {variant.display_name}: "
                        f"{response.status_code} - {response.text[:300]}"
                    )

            except Exception as e:
                failed_count += 1
                _logger.error(
                    f"[PS COMBO] Exception for {variant.display_name}: {str(e)}"
                )

        _logger.info(
            f"[PS COMBO] Batch done — "
            f"Success: {success_count}, Failed: {failed_count}"
        )

    def _create_ps_attribute_for_variant(self, name):
        """Create a PS product_option and return its ID."""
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
                auth=AUTH, headers=HEADERS,
                data=xml_data.encode('utf-8'), timeout=30,
            )
            if resp.status_code in [200, 201]:
                root = ET.fromstring(resp.content)
                id_elem = root.find('.//product_option/id')
                if id_elem is not None:
                    return int(id_elem.text)
        except Exception as e:
            _logger.error(f"[PS COMBO] Error creating attribute '{name}': {e}")
        return None

    def _create_ps_attribute_value_for_variant(self, name, ps_attr_id):
        """Create a PS product_option_value and return its ID."""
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
                auth=AUTH, headers=HEADERS,
                data=xml_data.encode('utf-8'), timeout=30,
            )
            if resp.status_code in [200, 201]:
                root = ET.fromstring(resp.content)
                id_elem = root.find('.//product_option_value/id')
                if id_elem is not None:
                    return int(id_elem.text)
        except Exception as e:
            _logger.error(
                f"[PS COMBO] Error creating attribute value '{name}': {e}"
            )
        return None

    def action_delete_combination_prestashop(self):
        """Delete selected variants from both PrestaShop and Odoo."""
        from odoo.exceptions import UserError

        if not self:
            raise UserError("No variant selected.")

        success_variants = []
        failed_variants  = []

        for variant in self:
            variant_name = variant.display_name

            if not variant.id_prestashop_variant:
                _logger.warning(
                    f"[PS COMBO] {variant_name} has no PS combination ID"
                )
                failed_variants.append(variant_name)
                continue

            try:
                resp = requests.delete(
                    f"{PRESTASHOP_URL}/combinations/"
                    f"{variant.id_prestashop_variant}",
                    auth=AUTH,
                    timeout=60,
                )
                if resp.status_code in [200, 204, 404]:
                    success_variants.append(variant_name)
                    variant.unlink()
                else:
                    failed_variants.append(variant_name)
                    _logger.error(
                        f"[PS COMBO] Failed to delete combination "
                        f"{variant.id_prestashop_variant}: "
                        f"{resp.status_code} - {resp.text[:200]}"
                    )
            except Exception as e:
                failed_variants.append(variant_name)
                _logger.error(
                    f"[PS COMBO] Exception deleting {variant_name}: {e}"
                )

        parts = []
        if success_variants:
            parts.append(
                f"Deleted ({len(success_variants)}): "
                f"{', '.join(success_variants[:5])}"
            )
        if failed_variants:
            parts.append(
                f"Failed ({len(failed_variants)}): "
                f"{', '.join(failed_variants[:5])}"
            )

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'Deletion Summary',
                'message': '\n'.join(parts),
                'type': 'success' if not failed_variants else 'warning',
                'sticky': False,
            }
        }

    def action_export_variant_images_batch(self):
        """Export variant images to PrestaShop in background queue jobs."""
        from odoo.exceptions import UserError

        if not self:
            raise UserError("No variant selected.")

        BATCH_SIZE = 20
        variants_to_export = []

        for variant in self:
            if not variant.id_prestashop_variant:
                _logger.warning(
                    f"[PS IMG] Skipped {variant.display_name}: "
                    f"no PrestaShop variant ID"
                )
                continue
            if not variant.x_studio_image1:
                _logger.warning(
                    f"[PS IMG] Skipped {variant.display_name}: "
                    f"no image URLs"
                )
                continue
            variants_to_export.append(variant)

        if not variants_to_export:
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': 'No Variants to Export',
                    'message': 'No valid variant images found for export.',
                    'type': 'warning',
                    'sticky': False,
                }
            }

        total_variants = len(variants_to_export)
        total_batches  = (total_variants + BATCH_SIZE - 1) // BATCH_SIZE
        _logger.info(
            f"[PS IMG] Creating {total_batches} jobs "
            f"for {total_variants} variants"
        )

        for i in range(0, total_variants, BATCH_SIZE):
            batch     = variants_to_export[i:i + BATCH_SIZE]
            batch_ids = [v.id for v in batch]
            self.with_delay(
                description=(
                    f"Export PS Variant Images "
                    f"(Batch {(i // BATCH_SIZE) + 1}/{total_batches})"
                )
            )._job_export_variant_images_batch(batch_ids)

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'Export Started!',
                'message': (
                    f'{total_variants} variant(s) queued for image export '
                    f'in {total_batches} batch(es).'
                ),
                'type': 'success',
                'sticky': True,
            }
        }

    def _job_export_variant_images_batch(self, variant_ids):
        """Background job: export images for a batch of variants."""
        variants = self.browse(variant_ids)
        if not variants:
            return
        for variant in variants:
            try:
                self._export_single_variant_images(variant)
            except Exception as e:
                _logger.error(
                    f"[PS IMG] Failed for {variant.display_name}: {str(e)}"
                )
        _logger.info(
            f"[PS IMG] Batch completed for {len(variants)} variant(s)"
        )

    def _export_single_variant_images(self, variant):
        """
        Upload images from x_studio_image1 to PS for a single variant
        and associate them with the combination.
        Uses raw XML string to preserve xmlns:xlink namespace and avoid
        wiping product_option_values on the combination PUT.
        """
        if not variant.id_prestashop_variant:
            return
        if not variant.product_tmpl_id.id_prestashop:
            return
        if not variant.x_studio_image1:
            return

        image_urls = [
            url.strip()
            for url in variant.x_studio_image1.split(';')
            if url.strip()
        ]
        if not image_urls:
            return

        uploaded_image_ids = []

        # ── Upload each image ─────────────────────────────────────────
        for idx, image_url in enumerate(image_urls, 1):
            try:
                response = requests.get(image_url, timeout=30)
                if response.status_code != 200:
                    _logger.error(
                        f"[PS IMG] {variant.display_name}: "
                        f"failed to download {image_url}"
                    )
                    continue

                # Convert to JPEG if format is not supported by PS (e.g. AVIF)
                image_data = response.content
                try:
                    import io
                    import pillow_avif  # noqa: registers AVIF support in Pillow
                    from PIL import Image as PilImage
                    img = PilImage.open(io.BytesIO(image_data))
                    if img.format not in ('JPEG', 'PNG', 'GIF', 'WEBP', None):
                        buf = io.BytesIO()
                        img.convert('RGB').save(buf, format='JPEG', quality=85)
                        image_data = buf.getvalue()
                        _logger.info(
                            f"[PS IMG] Converted {img.format} → JPEG for "
                            f"{variant.display_name}"
                        )
                except Exception:
                    pass  # use raw bytes if conversion fails

                files = {
                    'image': (
                        f'variant_{variant.id_prestashop_variant}_{idx}.jpg',
                        image_data,
                        'image/jpeg',
                    )
                }
                upload_resp = requests.post(
                    f"{PRESTASHOP_URL}/images/products/"
                    f"{variant.product_tmpl_id.id_prestashop}",
                    auth=AUTH,
                    files=files,
                    timeout=60,
                )
                if upload_resp.status_code in [200, 201]:
                    root = ET.fromstring(upload_resp.content)
                    img_id_elem = root.find('.//image/id')
                    if img_id_elem is not None:
                        uploaded_image_ids.append(int(img_id_elem.text))
                        _logger.info(
                            f"[PS IMG] Uploaded image {idx} for "
                            f"{variant.display_name} "
                            f"→ PS image ID {img_id_elem.text}"
                        )
                else:
                    _logger.error(
                        f"[PS IMG] Upload failed for "
                        f"{variant.display_name}: "
                        f"{upload_resp.status_code} - {upload_resp.text[:200]}"
                    )
            except Exception as e:
                _logger.error(
                    f"[PS IMG] Error uploading image {idx} for "
                    f"{variant.display_name}: {str(e)}"
                )

        if not uploaded_image_ids:
            return

        # ── Associate images with combination (raw XML) ───────────────
        try:
            get_resp = requests.get(
                f"{PRESTASHOP_URL}/combinations/"
                f"{variant.id_prestashop_variant}",
                auth=AUTH,
                params={'display': 'full'},
                timeout=30,
            )
            if get_resp.status_code != 200:
                _logger.error(
                    f"[PS IMG] GET combination failed for "
                    f"{variant.display_name}: {get_resp.status_code}"
                )
                return

            raw_xml = get_resp.content.decode('utf-8')

            images_xml = '<images>' + ''.join(
                f'<image><id><![CDATA[{img_id}]]></id></image>'
                for img_id in uploaded_image_ids
            ) + '</images>'

            if '<images>' in raw_xml:
                raw_xml = re.sub(
                    r'<images>.*?</images>',
                    images_xml,
                    raw_xml,
                    flags=re.DOTALL,
                )
            else:
                raw_xml = raw_xml.replace(
                    '</associations>',
                    images_xml + '</associations>',
                )

            put_resp = requests.put(
                f"{PRESTASHOP_URL}/combinations/"
                f"{variant.id_prestashop_variant}",
                auth=AUTH,
                headers=HEADERS,
                data=raw_xml.encode('utf-8'),
                timeout=30,
            )
            if put_resp.status_code in [200, 201]:
                _logger.info(
                    f"[PS IMG] Images associated with combination "
                    f"{variant.id_prestashop_variant} "
                    f"for {variant.display_name}: {uploaded_image_ids}"
                )
            else:
                _logger.error(
                    f"[PS IMG] PUT combination failed for "
                    f"{variant.display_name}: "
                    f"{put_resp.status_code} - {put_resp.text[:200]}"
                )
        except Exception as e:
            _logger.error(
                f"[PS IMG] Failed to associate images for "
                f"{variant.display_name}: {str(e)}"
            )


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
        Before creating, checks if a category with the same name+parent
        already exists in PS to avoid duplicates.
        After creation, saves the new PS id back on the Odoo record.
        """
        _logger.info("[Odoo->PS] Exporting new categories to PrestaShop...")

        # Fetch full PS category tree: {ps_id: {name, id_parent}}
        ps_categories = self._fetch_ps_category_full_map()

        # Build name+parent lookup: {(name_lower, parent_ps_id): ps_id}
        ps_name_parent_to_id = {}
        for ps_id, info in ps_categories.items():
            key = (info['name'].lower(), info['id_parent'])
            ps_name_parent_to_id[key] = ps_id

        # Also keep simple name map for parent resolution
        ps_name_to_id = {info['name'].lower(): ps_id
                         for ps_id, info in ps_categories.items()}

        # All Odoo categories without a PrestaShop ID yet
        cats_to_export = self.env['product.category'].search([
            ('id_prestashop', '=', 0),
        ])

        if not cats_to_export:
            _logger.info("[Odoo->PS] No new categories to export.")
            return

        _logger.info(f"[Odoo->PS] {len(cats_to_export)} categories to export.")

        remaining = list(cats_to_export)
        for _pass in range(20):
            if not remaining:
                break
            progress = False
            next_remaining = []
            for cat in remaining:
                ps_parent_id = self._resolve_ps_parent_id(cat, ps_name_to_id)
                if ps_parent_id is None:
                    next_remaining.append(cat)
                    continue

                # ── Check if this category already exists in PS ────────────
                # Match by name + parent to avoid duplicates
                existing_ps_id = ps_name_parent_to_id.get(
                    (cat.name.strip().lower(), ps_parent_id)
                )
                if existing_ps_id:
                    # Already exists — just link it back to Odoo
                    cat.write({'id_prestashop': existing_ps_id})
                    ps_name_to_id[cat.name.lower()] = existing_ps_id
                    result['categories_existing'] = result.get('categories_existing', 0) + 1
                    _logger.info(
                        f"[Odoo->PS] Category already in PS: '{cat.name}' "
                        f"→ PS ID {existing_ps_id} (linked, not duplicated)"
                    )
                    progress = True
                    continue

                # ── Create in PS ───────────────────────────────────────────
                new_ps_id = self._create_ps_category(cat.name, ps_parent_id)
                if new_ps_id:
                    cat.write({'id_prestashop': new_ps_id})
                    ps_name_to_id[cat.name.lower()] = new_ps_id
                    ps_name_parent_to_id[(cat.name.strip().lower(), ps_parent_id)] = new_ps_id
                    result['categories_exported'] += 1
                    _logger.info(
                        f"[Odoo->PS] Category exported: '{cat.name}' "
                        f"→ PS ID {new_ps_id}"
                    )
                    progress = True
                else:
                    result['errors'] += 1
                    next_remaining.append(cat)

            remaining = next_remaining
            if not progress:
                _logger.warning(
                    f"[Odoo->PS] {len(remaining)} categories could not be exported"
                )
                result['errors'] += len(remaining)
                break

    def _fetch_ps_category_full_map(self):
        """
        Return {ps_id: {name, id_parent}} for all existing PS categories.
        Used to detect duplicates by name+parent before creating.
        """
        cat_map = {}
        try:
            resp = requests.get(
                f"{PRESTASHOP_URL}/categories",
                auth=AUTH,
                params={"display": "full", "limit": "10000"},
                timeout=60,
            )
            if resp.status_code != 200:
                return cat_map
            root = ET.fromstring(resp.content)
            for cat in root.findall(".//category"):
                id_elem     = cat.find("id")
                parent_elem = cat.find("id_parent")
                name_elem   = cat.find(f".//name/language[@id='{LANG_ID}']")
                if id_elem is not None and name_elem is not None and name_elem.text:
                    ps_id = int(id_elem.text)
                    cat_map[ps_id] = {
                        'name':      name_elem.text.strip(),
                        'id_parent': int(parent_elem.text) if parent_elem is not None else 0,
                    }
        except Exception as e:
            _logger.error(f"[Odoo->PS] Error fetching PS category map: {e}")
        return cat_map

    def _fetch_ps_category_name_map(self):
        """
        Return {name_lower: ps_id} for all existing PS categories.
        Kept for compatibility with _resolve_ps_parent_id.
        """
        full_map = self._fetch_ps_category_full_map()
        return {info['name'].lower(): ps_id for ps_id, info in full_map.items()}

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

        # Fetch ALL existing PS attributes by name to avoid duplicates
        ps_attr_name_to_id = {}  # {attr_name_lower: ps_attr_id}
        ps_attr_values_map = {}  # {ps_attr_id: {value_name_lower: ps_value_id}}
        try:
            resp_opts = requests.get(
                f"{PRESTASHOP_URL}/product_options",
                auth=AUTH,
                params={"display": "full", "limit": "10000"},
                timeout=30,
            )
            if resp_opts.status_code == 200:
                root_opts = ET.fromstring(resp_opts.content)
                for opt in root_opts.findall(".//product_option"):
                    o_id   = opt.find("id")
                    o_name = opt.find(f".//name/language[@id='{LANG_ID}']")
                    if o_id is not None and o_name is not None and o_name.text:
                        ps_attr_name_to_id[o_name.text.strip().lower()] = int(o_id.text)
        except Exception as e:
            _logger.warning(f"[Odoo->PS] Could not prefetch attributes: {e}")

        # Fetch ALL existing PS attribute values to avoid duplicates
        try:
            resp_vals = requests.get(
                f"{PRESTASHOP_URL}/product_option_values",
                auth=AUTH,
                params={"display": "full", "limit": "10000"},
                timeout=60,
            )
            if resp_vals.status_code == 200:
                root_vals = ET.fromstring(resp_vals.content)
                for v in root_vals.findall(".//product_option_value"):
                    v_id   = v.find("id")
                    v_grp  = v.find("id_attribute_group")
                    v_name = v.find(f".//name/language[@id='{LANG_ID}']")
                    if v_id is not None and v_grp is not None and v_name is not None and v_name.text:
                        grp_id = int(v_grp.text)
                        ps_attr_values_map.setdefault(grp_id, {})
                        ps_attr_values_map[grp_id][v_name.text.strip().lower()] = int(v_id.text)
        except Exception as e:
            _logger.warning(f"[Odoo->PS] Could not prefetch attribute values: {e}")

        for attr in attrs_to_export:
            # ── Check if attribute already exists in PS by name ───────────────
            existing_ps_attr_id = ps_attr_name_to_id.get(attr.name.strip().lower())
            if existing_ps_attr_id:
                # Already exists — link it without creating a duplicate
                attr.write({'id_prestashop': existing_ps_attr_id})
                result['attributes_exported'] += 1
                _logger.info(
                    f"[Odoo->PS] Attribute already in PS: '{attr.name}' "
                    f"-> PS ID {existing_ps_attr_id} (linked, not duplicated)"
                )
                new_ps_id = existing_ps_attr_id
            else:
                # Create new attribute in PS
                new_ps_id = self._create_ps_attribute(attr.name)
                if not new_ps_id:
                    result['errors'] += 1
                    continue
                attr.write({'id_prestashop': new_ps_id})
                ps_attr_name_to_id[attr.name.strip().lower()] = new_ps_id
                result['attributes_exported'] += 1
                _logger.info(
                    f"[Odoo->PS] Attribute exported: '{attr.name}' -> PS ID {new_ps_id}"
                )

            # ── Export values — check existing before creating ────────────────
            existing_ps_values = ps_attr_values_map.get(new_ps_id, {})
            values_to_export = attr.value_ids.filtered(lambda v: not v.id_prestashop)
            for val in values_to_export:
                existing_val_id = existing_ps_values.get(val.name.strip().lower())
                if existing_val_id:
                    val.write({'id_prestashop': existing_val_id})
                    result['values_exported'] += 1
                    _logger.info(
                        f"[Odoo->PS] Value already in PS: '{val.name}' "
                        f"-> PS ID {existing_val_id} (linked)"
                    )
                    continue

                new_val_ps_id = self._create_ps_attribute_value(val.name, new_ps_id)
                if not new_val_ps_id:
                    result['errors'] += 1
                    continue
                val.write({'id_prestashop': new_val_ps_id})
                existing_ps_values[val.name.strip().lower()] = new_val_ps_id
                result['values_exported'] += 1
                _logger.info(
                    f"[Odoo->PS] Value exported: '{val.name}' "
                    f"(attr: '{attr.name}') -> PS ID {new_val_ps_id}"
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