from odoo import models, fields
from odoo.exceptions import UserError
import datetime
import base64
import re
import requests


# ══════════════════════════════════════════════════════════════════════════════
# Shared mixin — must be defined FIRST so other classes can inherit from it
# ══════════════════════════════════════════════════════════════════════════════

class ImportMixin(models.AbstractModel):
    _name        = 'import.mixin'
    _description = 'Shared import summary helper'

    def _parse_image_urls(self, raw):
<<<<<<< HEAD
        if not raw:
            return []
        parts   = re.split(r'[;\n]', str(raw))
        urls    = []
=======
        """
        Parse image URLs from any separator format.
        Handles:
          - Semicolon-separated: url1;url2;url3
          - Newline-separated:   url1\nurl2\nurl3
          - Mixed with internal whitespace/newlines inside a URL:
              https://\noutletna/\nimg/\n12658.jpg;url2
        Returns a clean list of full URLs with all internal whitespace removed.
        """
        if not raw:
            return []
        # Split on ; or newline
        parts = re.split(r'[;\n]', str(raw))
        urls = []
>>>>>>> d73611f92587a30e9f2d9161045ea32225056521
        current = ''
        for part in parts:
            stripped = part.strip()
            if not stripped:
                continue
<<<<<<< HEAD
=======
            # If it looks like a URL start → it's a new URL
>>>>>>> d73611f92587a30e9f2d9161045ea32225056521
            if stripped.lower().startswith('http'):
                if current:
                    urls.append(re.sub(r'\s+', '', current))
                current = stripped
            else:
<<<<<<< HEAD
=======
                # It's a continuation of the previous URL (broken across lines)
>>>>>>> d73611f92587a30e9f2d9161045ea32225056521
                current += stripped
        if current:
            urls.append(re.sub(r'\s+', '', current))
        return [u for u in urls if u]

    def _url_to_b64(self, url):
        try:
            response = requests.get(url, timeout=10)
            response.raise_for_status()
            return base64.b64encode(response.content).decode('utf-8')
        except Exception:
            return False

    def _return_summary(self, success_count, errors):
        summary_lines = [f"✅ {success_count} enregistrement(s) importé(s) avec succès."]
        if errors:
            summary_lines.append(f"⚠️ {len(errors)} enregistrement(s) en échec :\n")
            summary_lines.extend(f"  • {e}" for e in errors)

        if not success_count and errors:
            raise UserError("\n".join(summary_lines))

        return {
            'type': 'ir.actions.client',
            'tag':  'display_notification',
            'params': {
                'title':   'Import terminé',
                'message': "\n".join(summary_lines),
                'type':    'warning' if errors else 'success',
                'sticky':  bool(errors),
            }
        }


# ══════════════════════════════════════════════════════════════════════════════
# Import Article
# ══════════════════════════════════════════════════════════════════════════════

class ImportArticle(models.TransientModel):
    _name        = 'import.article'
    _description = 'Import Article'
    _inherit     = ['import.mixin']

    def action_import_article(self):
        active_ids = self.env.context.get('active_ids', [])
        records    = self.env['app.article'].browse(active_ids)

        if not records:
            raise UserError("No records selected.")

        errors        = []
        success_count = 0

        for record in records:
            if record.is_validate:
                continue

            try:
<<<<<<< HEAD
                # ── Category — find first segment anywhere, walk the rest down ─
                def find_category_by_path(path):
                    if not path:
                        return False
                    segments = [s.strip() for s in path.split('/') if s.strip()]
                    if not segments:
                        return False
                    first = self.env['product.category'].search(
                        [('name', '=', segments[0])], limit=1
                    )
                    if not first:
                        return False
                    if len(segments) == 1:
                        return first
                    parent_id = first.id
                    category  = first
                    for segment in segments[1:]:
                        category = self.env['product.category'].search([
                            ('name',      '=', segment),
                            ('parent_id', '=', parent_id),
                        ], limit=1)
                        if not category:
                            return False
                        parent_id = category.id
                    return category

                category = find_category_by_path(record.categorie_nom_complet)
=======
                # ── Category ──────────────────────────────────────────────────
                category = self.env['product.category'].search(
                    [('name', '=', record.categorie_nom_complet)], limit=1
                )
>>>>>>> d73611f92587a30e9f2d9161045ea32225056521
                if not category:
                    errors.append(
                        f"[{record.nom}] Catégorie introuvable : '{record.categorie_nom_complet}'"
                    )
                    continue

<<<<<<< HEAD
                # ── Tax (optional) ────────────────────────────────────────────
=======
                # ── Tax (optional — skip gracefully if TVA is empty) ──────────
>>>>>>> d73611f92587a30e9f2d9161045ea32225056521
                tax_name = False
                if record.tva:
                    tax_name = self.env['account.tax'].search(
                        [('amount', '=', record.tva)], limit=1
                    )
                    if not tax_name:
                        errors.append(
                            f"[{record.nom}] Taxe introuvable pour le taux : {record.tva}%"
                        )
                        continue

<<<<<<< HEAD
                # ── Product template — search by name + category ───────────────
                existing_product_template = self.env['product.template'].search([
                    ('name',     '=', record.nom),
                    ('categ_id', '=', category.id),
                ], limit=1)
=======
                # ── Product template ──────────────────────────────────────────
                existing_product_template = self.env['product.template'].search(
                    [('x_studio_item_id', '=', record.itemid)], limit=1
                )
>>>>>>> d73611f92587a30e9f2d9161045ea32225056521

                # ── Attribute helpers ─────────────────────────────────────────
                def get_or_create_attribute(name):
                    attribute = self.env['product.attribute'].search(
                        [('name', '=', name)], limit=1
                    )
                    if not attribute:
                        attribute = self.env['product.attribute'].create({'name': name})
                    return attribute

                def get_or_create_attribute_value(attribute, value):
                    if not value:
                        return False
<<<<<<< HEAD
=======
                    # Always cast to str — avoids int(40) vs str('40') mismatch from Excel
>>>>>>> d73611f92587a30e9f2d9161045ea32225056521
                    str_value = str(value).strip()
                    existing_value = self.env['product.attribute.value'].search([
                        ('name',         '=', str_value),
                        ('attribute_id', '=', attribute.id)
                    ], limit=1)
                    if not existing_value:
                        existing_value = self.env['product.attribute.value'].create({
                            'name':         str_value,
                            'attribute_id': attribute.id,
                        })
                    return existing_value

                couleur_attribute    = get_or_create_attribute('Color')
                collection_attribute = get_or_create_attribute('Collection')
                size_attribute       = get_or_create_attribute('Size')

                couleur_value    = get_or_create_attribute_value(couleur_attribute,    record.couleur)
                size_value       = get_or_create_attribute_value(size_attribute,       record.taille)
                collection_value = get_or_create_attribute_value(
                    collection_attribute, getattr(record, 'collection', False)
                )

                has_variants = bool(couleur_value or size_value or collection_value)

<<<<<<< HEAD
                # ── Parse & normalize image URLs ──────────────────────────────
                urls = self._parse_image_urls(record.image_url)
=======
                # ── Parse image URLs (handles ; and \n and broken lines) ───────
                urls = self._parse_image_urls(record.image_url)

                # ── Store cleaned URLs back to app.article (newline-separated)
                # so _compute_image_preview and get_all_image_urls work correctly
>>>>>>> d73611f92587a30e9f2d9161045ea32225056521
                if urls:
                    cleaned_image_url = "\n".join(urls)
                    if record.image_url != cleaned_image_url:
                        record.write({'image_url': cleaned_image_url})

                # ── Create template if missing ────────────────────────────────
                if not existing_product_template:
                    vals_list = {
<<<<<<< HEAD
                        'name':           record.nom,
                        'expense_policy': 'cost',
                        'detailed_type':  'product',
                        'categ_id':       category.id,
                        'list_price':     record.sales_price or 0 if not has_variants else 0,
                        'taxes_id':       [(6, 0, [tax_name.id])] if tax_name else [(6, 0, [])],
                        'standard_price': record.prix_achat or 0 if not has_variants else 0,
                    }
                    # Add custom fields only if they exist on product.template
                    tmpl_fields = self.env['product.template']._fields
                    if record.hs_code_origine and 'hs_code' in tmpl_fields:
                        vals_list['hs_code'] = record.hs_code_origine
                    if record.marque and 'arque' in tmpl_fields:
                        vals_list['marque'] = record.marque
                    if record.origine and 'origine_pays' in tmpl_fields:
                        vals_list['origine_pays'] = record.origine
                    if record.composition and 'composition' in tmpl_fields:
                        vals_list['composition'] = record.composition

=======
                        'name':                  record.nom,
                        'x_studio_item_id':      record.itemid,
                        'x_studio_hs_code':      record.hs_code_origine,
                        'x_studio_marque':       record.marque,
                        'x_studio_origine_pays': record.origine,
                        'x_studio_composition':  record.composition,
                        'expense_policy':         'cost',
                        'detailed_type':          'product',
                        'categ_id':               category.id,
                        'list_price':             record.sales_price or 0 if not has_variants else 0,
                        'taxes_id':               [(6, 0, [tax_name.id])] if tax_name else [(6, 0, [])],
                        'standard_price':         record.prix_achat or 0 if not has_variants else 0,
                    }
>>>>>>> d73611f92587a30e9f2d9161045ea32225056521
                    existing_product_template = self.env['product.template'].with_context(
                        create_product_product=False
                    ).create(vals_list)

                # ── Attribute lines ───────────────────────────────────────────
                def create_or_get_attribute_line(product_template, attribute, value):
                    existing_line = self.env['product.template.attribute.line'].search([
                        ('product_tmpl_id', '=', product_template.id),
                        ('attribute_id',    '=', attribute.id)
                    ], limit=1)
                    if not existing_line:
                        existing_line = self.env['product.template.attribute.line'].with_context(
                            create_product_product=False
                        ).create({
                            'product_tmpl_id': product_template.id,
                            'attribute_id':    attribute.id,
                            'value_ids':       [(4, value.id)] if value else []
                        })
                    else:
                        if value and value.id not in existing_line.value_ids.ids:
                            existing_line.with_context(create_product_product=False).write(
                                {'value_ids': [(4, value.id)]}
                            )
                    return existing_line

                attribute_lines = {}
                if couleur_value:
                    attribute_lines['Color']      = create_or_get_attribute_line(
                        existing_product_template, couleur_attribute, couleur_value
                    )
                if collection_value:
                    attribute_lines['Collection'] = create_or_get_attribute_line(
                        existing_product_template, collection_attribute, collection_value
                    )
                if size_value:
                    attribute_lines['Size']       = create_or_get_attribute_line(
                        existing_product_template, size_attribute, size_value
                    )

                # ── Template attribute values (PTAV) ──────────────────────────
                def get_or_create_template_attribute_value(value, line, price_extra=0):
                    if not value or not line:
                        return False
                    existing_ptav = self.env['product.template.attribute.value'].search([
                        ('product_attribute_value_id', '=', value.id),
                        ('attribute_line_id',          '=', line.id)
                    ], limit=1)
                    if not existing_ptav:
                        existing_ptav = self.env['product.template.attribute.value'].create({
                            'product_attribute_value_id': value.id,
                            'attribute_line_id':          line.id,
                            'product_tmpl_id':            existing_product_template.id,
                            'price_extra':                price_extra,
                        })
                    else:
                        if price_extra != 0:
                            existing_ptav.write({'price_extra': price_extra})
                    return existing_ptav

                base_price      = existing_product_template.list_price or 0
                variant_price   = float(record.sales_price or 0)
                price_extra     = variant_price - base_price
                ptav_values     = []
                first_attribute = True

                for attr_value, attr_line_key in [
                    (couleur_value,    'Color'),
                    (collection_value, 'Collection'),
                    (size_value,       'Size'),
                ]:
                    if attr_value and attribute_lines.get(attr_line_key):
                        ptav = get_or_create_template_attribute_value(
                            attr_value,
                            attribute_lines[attr_line_key],
                            price_extra if first_attribute else 0
                        )
                        if ptav:
                            ptav_values.append(ptav.id)
                            first_attribute = False

                # ── Variant or simple product ─────────────────────────────────
                if has_variants:
                    existing_variant_with_attrs = False
                    if ptav_values:
                        all_variants = self.env['product.product'].search([
                            ('product_tmpl_id', '=', existing_product_template.id)
                        ])
                        for variant in all_variants:
                            if set(variant.product_template_attribute_value_ids.ids) == set(ptav_values):
                                existing_variant_with_attrs = variant
                                break

                    variant_vals = {
                        'default_code':   record.barcode,
                        'barcode':        record.barcode,
                        'standard_price': float(record.prix_achat or 0),
                        'weight':         record.poids_net or 0,
                    }

                    if existing_variant_with_attrs:
                        existing_variant_with_attrs.write(variant_vals)
                    elif ptav_values:
                        variant_vals.update({
                            'product_tmpl_id': existing_product_template.id,
                            'product_template_attribute_value_ids': [(6, 0, ptav_values)],
                        })
                        self.env['product.product'].create(variant_vals)

                else:
                    # ── Images → product.template + product.image gallery ─────
                    if urls:
<<<<<<< HEAD
=======
                        # First URL → main template image
>>>>>>> d73611f92587a30e9f2d9161045ea32225056521
                        if not existing_product_template.image_1920:
                            image_data = self._url_to_b64(urls[0])
                            if image_data:
                                existing_product_template.write({'image_1920': image_data})

<<<<<<< HEAD
=======
                        # All URLs → product.image gallery (deduped by URL in name)
>>>>>>> d73611f92587a30e9f2d9161045ea32225056521
                        existing_gallery_names = self.env['product.image'].search([
                            ('product_tmpl_id', '=', existing_product_template.id),
                        ]).mapped('name')

                        for index, url in enumerate(urls, start=1):
                            if url not in existing_gallery_names:
                                image_data = self._url_to_b64(url)
                                if image_data:
                                    self.env['product.image'].create({
                                        'product_tmpl_id': existing_product_template.id,
                                        'name':            url,
                                        'sequence':        index,
                                        'image_1920':      image_data,
                                    })

                record.write({
                    'is_product':    True,
                    'is_barcode':    True,
                    'date_creation': fields.Date.today(),
                    'is_validate':   True,
                })
                success_count += 1

            except Exception as e:
                errors.append(f"[{record.nom}] Erreur inattendue : {str(e)}")
                continue

        return self._return_summary(success_count, errors)


# ══════════════════════════════════════════════════════════════════════════════
# Import Categorie
# ══════════════════════════════════════════════════════════════════════════════

class ImportCategorie(models.TransientModel):
    _name        = 'import.categorie'
    _description = 'Import Categorie'
    _inherit     = ['import.mixin']

    def action_import_categorie(self):
        active_ids = self.env.context.get('active_ids', [])
        records    = self.env['app.categorie'].browse(active_ids)

        if not records:
            raise UserError("Aucun enregistrement sélectionné.")

<<<<<<< HEAD
        # ── Accounting config — create if not found ───────────────────────────
        def get_or_create_account(code, name, account_type):
            account = self.env['account.account'].search(
                [('code', '=', code)], limit=1
            )
            if not account:
                account = self.env['account.account'].create({
                    'code':         code,
                    'name':         name,
                    'account_type': account_type,
                })
            return account

        def get_or_create_journal(name):
            journal = self.env['account.journal'].search(
                [('name', '=', name)], limit=1
            )
            if not journal:
                journal = self.env['account.journal'].create({
                    'name': name,
                    'type': 'general',
                    'code': 'VALST',
                })
            return journal

        stock_valuation_account = get_or_create_account(
            '611400', 'Valorisation des stocks', 'expense'
        )
        stock_input_account     = get_or_create_account(
            '611200', 'Entrée stock',            'expense'
        )
        stock_output_account    = get_or_create_account(
            '311200', 'Sortie stock',            'asset_current'
        )
        stock_journal           = get_or_create_journal('Valorisation des stocks')
=======
        stock_valuation_account = self.env['account.account'].search(
            [('code', '=', '611400')], limit=1
        )
        stock_input_account = self.env['account.account'].search(
            [('code', '=', '611200')], limit=1
        )
        stock_output_account = self.env['account.account'].search(
            [('code', '=', '311200')], limit=1
        )
        stock_journal = self.env['account.journal'].search(
            [('name', '=', 'Valorisation des stocks')], limit=1
        )

        missing = []
        if not stock_valuation_account: missing.append("Compte 611400 (valorisation stock)")
        if not stock_input_account:     missing.append("Compte 611200 (entrée stock)")
        if not stock_output_account:    missing.append("Compte 311200 (sortie stock)")
        if not stock_journal:           missing.append("Journal 'Valorisation des stocks'")
        if missing:
            raise UserError(
                "Paramètres comptables introuvables :\n"
                + "\n".join(f"  • {m}" for m in missing)
            )
>>>>>>> d73611f92587a30e9f2d9161045ea32225056521

        errors        = []
        success_count = 0

        for record in records:
            if record.is_validate:
                continue

            try:
                category_list = [
                    record.marque,
                    record.gender,
                    record.type,
                    record.sous_categor,
                    record.niveau_2,
                    record.niveau_3,
                    record.niveau_4,
                    record.niveau_5,
                    record.niveau_6,
                ]

                parent_id = None
                for category_name in category_list:
                    if not category_name:
                        continue
                    existing_category = self.env['product.category'].search([
                        ('name',      '=', category_name),
                        ('parent_id', '=', parent_id),
                    ], limit=1)
                    if existing_category:
                        parent_id = existing_category.id
                    else:
                        new_category = self.env['product.category'].create({
<<<<<<< HEAD
                            'name':                                   category_name,
                            'parent_id':                              parent_id,
=======
                            'name':      category_name,
                            'parent_id': parent_id,
>>>>>>> d73611f92587a30e9f2d9161045ea32225056521
                            'property_cost_method':                   'average',
                            'property_valuation':                     'real_time',
                            'property_stock_valuation_account_id':    stock_valuation_account.id,
                            'property_stock_account_input_categ_id':  stock_input_account.id,
                            'property_stock_account_output_categ_id': stock_output_account.id,
                            'property_stock_journal':                 stock_journal.id,
                        })
                        parent_id = new_category.id

                record.write({
                    'is_validate':   True,
                    'date_creation': fields.Datetime.now(),
                })
                success_count += 1

            except Exception as e:
                errors.append(
                    f"[{record.sous_categor or record.marque}] Erreur inattendue : {str(e)}"
                )
                continue

        return self._return_summary(success_count, errors)


# ══════════════════════════════════════════════════════════════════════════════
# Import Facture
# ══════════════════════════════════════════════════════════════════════════════

class ImportFacture(models.TransientModel):
    _name        = 'import.facture'
    _description = 'Import Facture'
    _inherit     = ['import.mixin']

    def action_import_facture(self):
        active_ids = self.env.context.get('active_ids', [])
        records    = self.env['app.facture'].browse(active_ids)

        if not records:
            raise UserError("Aucun enregistrement sélectionné.")

        errors        = []
        success_count = 0

        for record in records:
            if record.is_validate:
                continue

            try:
                # ── Partner ───────────────────────────────────────────────────
                if not record.fournisseur_fact:
                    errors.append(f"[{record.description}] Fournisseur manquant.")
                    continue

                partner = self.env['res.partner'].search(
                    [('name', '=', record.fournisseur_fact)], limit=1
                )
                if not partner:
                    partner = self.env['res.partner'].create(
                        {'name': record.fournisseur_fact}
                    )

                # ── Warehouse & picking type ──────────────────────────────────
                if not record.entrepot_dest:
                    errors.append(f"[{record.description}] Entrepôt destination manquant.")
                    continue

                warehouse = self.env['stock.warehouse'].search(
                    [('code', 'ilike', record.entrepot_dest)], limit=1
                )
                if not warehouse:
                    errors.append(
                        f"[{record.description}] Entrepôt introuvable : '{record.entrepot_dest}'."
                    )
                    continue

                picking_type = self.env['stock.picking.type'].search(
                    [('warehouse_id', '=', warehouse.id)], limit=1
                )
                if not picking_type:
                    errors.append(
                        f"[{record.description}] Aucun type d'opération trouvé "
                        f"pour l'entrepôt '{warehouse.name}'."
                    )
                    continue

                # ── Product ───────────────────────────────────────────────────
                if not record.barcode:
                    errors.append(f"[{record.description}] Code-barres manquant.")
                    continue

                product = self.env['product.product'].search(
                    [('default_code', '=', record.barcode)], limit=1
                )
                if not product:
                    errors.append(
                        f"[{record.description}] Code-barres '{record.barcode}' "
                        f"introuvable dans Odoo."
                    )
                    continue

                # ── Currency ──────────────────────────────────────────────────
                currency = self.env['res.currency'].search(
                    [('name', 'ilike', record.currency)], limit=1
                ) if record.currency else self.env.company.currency_id

                # ── Purchase order (RFQ) ──────────────────────────────────────
                rfq = self.env['purchase.order'].search([
                    ('partner_id', '=', partner.id),
                    ('origin',     '=', record.num_dossier_import),
                    ('state',      '=', 'draft'),
                ], limit=1)

                if not rfq:
                    rfq = self.env['purchase.order'].create({
                        'partner_id':      partner.id,
                        'picking_type_id': picking_type.id,
                        'date_planned':    record.date_prev,
                        'origin':          record.num_dossier_import,
                        'currency_id':     currency.id,
                    })

                # ── Order line ────────────────────────────────────────────────
                rfq.write({
                    'order_line': [(0, 0, {
                        'product_id':       product.id,
                        'product_qty':      record.qty_prv,
                        'price_unit':       record.prix_achat or 0,
<<<<<<< HEAD
                        'package': record.package,
=======
                        'x_studio_package': record.package,
>>>>>>> d73611f92587a30e9f2d9161045ea32225056521
                    })]
                })

                record.write({
                    'is_validate':   True,
                    'date_creation': fields.Date.today(),
                })
                success_count += 1

            except Exception as e:
                errors.append(
                    f"[{record.description or record.barcode}] Erreur inattendue : {str(e)}"
                )
                continue

        return self._return_summary(success_count, errors)


# ══════════════════════════════════════════════════════════════════════════════
# Import Prix
# ══════════════════════════════════════════════════════════════════════════════

class ImportPrix(models.TransientModel):
    _name        = 'import.prix'
    _description = 'Import Prix'
    _inherit     = ['import.mixin']

    def action_import_prix(self):
        active_ids = self.env.context.get('active_ids', [])
        records    = self.env['app.prix'].browse(active_ids)

        if not records:
            raise UserError("Aucun enregistrement sélectionné.")

        errors        = []
        success_count = 0

        for record in records:
            if record.is_validate:
                continue

            try:
                # ── Pricelist ─────────────────────────────────────────────────
                if not record.groupe_de_prix:
                    errors.append(f"[{record.reference_article}] Groupe de prix manquant.")
                    continue

                pricelist = self.env['product.pricelist'].search(
                    [('name', 'ilike', record.groupe_de_prix)], limit=1
                )
                if not pricelist:
                    errors.append(
                        f"[{record.reference_article}] Groupe de prix introuvable : "
                        f"'{record.groupe_de_prix}'."
                    )
                    continue

                # ── Product ───────────────────────────────────────────────────
                if not record.code_barre:
                    errors.append(f"[{record.reference_article}] Code-barres manquant.")
                    continue

                product = self.env['product.product'].search(
                    [('default_code', '=', record.code_barre)], limit=1
                )
                if not product:
                    errors.append(
                        f"[{record.reference_article}] Code-barres '{record.code_barre}' "
                        f"introuvable dans Odoo."
                    )
                    continue

                # ── Expire overlapping item ───────────────────────────────────
                existing_item = self.env['product.pricelist.item'].search([
                    ('pricelist_id', '=', pricelist.id),
                    ('product_id',   '=', product.id),
                    ('date_end',     '<=', record.date_du),
                ], limit=1)

                if existing_item:
                    existing_item.write({
                        'date_end': (
                            datetime.datetime.today() - datetime.timedelta(days=1)
                        ).date()
                    })

                # ── Create new pricelist item ─────────────────────────────────
                self.env['product.pricelist.item'].create({
                    'applied_on':    '0_product_variant',
                    'pricelist_id':  pricelist.id,
                    'product_id':    product.id,
                    'fixed_price':   record.prix_de_vente,
                    'compute_price': 'fixed',
                    'min_quantity':  1,
                    'date_start':    record.date_du,
                    'date_end':      record.date_au,
                })

                record.write({
                    'is_validate':   True,
                    'date_creation': fields.Date.today(),
                })
                success_count += 1

            except Exception as e:
                errors.append(
                    f"[{record.reference_article or record.code_barre}] "
                    f"Erreur inattendue : {str(e)}"
                )
                continue

        return self._return_summary(success_count, errors)


# ══════════════════════════════════════════════════════════════════════════════
# Import Transfer
# ══════════════════════════════════════════════════════════════════════════════

class ImportTransfer(models.TransientModel):
    _name        = 'import.transfer'
    _description = 'Import Transfer'
    _inherit     = ['import.mixin']

    def action_import_transfer(self):
        active_ids = self.env.context.get('active_ids', [])
        records    = self.env['app.transfer'].browse(active_ids)

        if not records:
            raise UserError("Aucun enregistrement sélectionné.")

        errors        = []
        success_count = 0

        for record in records:
            if record.is_validate:
                continue

            try:
                # ── Source location ───────────────────────────────────────────
                if not record.emplacement_origine:
                    errors.append(f"[{record.barcode}] Emplacement d'origine manquant.")
                    continue

                location_src = self.env['stock.location'].search(
                    [('complete_name', 'ilike', record.emplacement_origine),
                     ('usage', '=', 'internal')],
                    limit=1
                )
                if not location_src:
                    errors.append(
                        f"[{record.barcode}] Emplacement d'origine introuvable : "
                        f"'{record.emplacement_origine}'."
                    )
                    continue

                # ── Destination location ──────────────────────────────────────
                if not record.emplacement_destination:
                    errors.append(f"[{record.barcode}] Emplacement de destination manquant.")
                    continue

                location_dest = self.env['stock.location'].search(
                    [('complete_name', 'ilike', record.emplacement_destination),
                     ('usage', '=', 'internal')],
                    limit=1
                )
                if not location_dest:
                    errors.append(
                        f"[{record.barcode}] Emplacement de destination introuvable : "
                        f"'{record.emplacement_destination}'."
                    )
                    continue

                # ── Picking type ──────────────────────────────────────────────
                picking_type = self.env['stock.picking.type'].search(
                    [('code', '=', 'internal'),
                     ('warehouse_id.lot_stock_id', '=', location_src.id)],
                    limit=1
                ) or self.env['stock.picking.type'].search(
                    [('code', '=', 'internal')], limit=1
                )
                if not picking_type:
                    errors.append(f"[{record.barcode}] Aucun type d'opération interne trouvé.")
                    continue

                # ── Product ───────────────────────────────────────────────────
                if not record.barcode:
                    errors.append(f"[{record.description}] Code-barres manquant.")
                    continue

                product = self.env['product.product'].search(
                    [('default_code', '=', record.barcode)], limit=1
                )
                if not product:
                    errors.append(
                        f"[{record.barcode}] Code-barres '{record.barcode}' "
                        f"introuvable dans Odoo."
                    )
                    continue

                # ── Contact (optional) ────────────────────────────────────────
                partner = False
                if record.contact:
                    partner = self.env['res.partner'].search(
                        [('name', '=', record.contact)], limit=1
                    )

                # ── Find or create stock picking ──────────────────────────────
                picking = False
                if record.picking:
                    picking = self.env['stock.picking'].search([
                        ('name',            '=', record.picking),
                        ('picking_type_id', '=', picking_type.id),
                        ('state', 'not in', ['done', 'cancel']),
                    ], limit=1)

                if not picking:
                    picking = self.env['stock.picking'].create({
                        'picking_type_id':  picking_type.id,
                        'location_id':      location_src.id,
                        'location_dest_id': location_dest.id,
                        'partner_id':       partner.id if partner else False,
                        'origin':           record.picking or False,
                        'scheduled_date':   record.derniere_importation or fields.Date.today(),
                    })

                # ── Move line ─────────────────────────────────────────────────
                self.env['stock.move'].create({
                    'name':             product.display_name,
                    'picking_id':       picking.id,
                    'product_id':       product.id,
                    'product_uom_qty':  record.demande,
                    'product_uom':      product.uom_id.id,
                    'location_id':      location_src.id,
                    'location_dest_id': location_dest.id,
                })

                record.write({
                    'is_validate':          True,
                    'derniere_importation': fields.Date.today(),
                })
                success_count += 1

            except Exception as e:
                errors.append(
                    f"[{record.barcode or record.description}] "
                    f"Erreur inattendue : {str(e)}"
                )
                continue

        return self._return_summary(success_count, errors)