from odoo import models, fields
from odoo.exceptions import UserError
import datetime
import base64
import re
import requests


# ══════════════════════════════════════════════════════════════════════════════
# Shared mixin
# ══════════════════════════════════════════════════════════════════════════════

class ImportMixin(models.AbstractModel):
    _name        = 'import.mixin'
    _description = 'Shared import summary helper'

    def _parse_image_urls(self, raw):
        if not raw:
            return []
        parts   = re.split(r'[;\n]', str(raw))
        urls    = []
        current = ''
        for part in parts:
            stripped = part.strip()
            if not stripped:
                continue
            if stripped.lower().startswith('http'):
                if current:
                    urls.append(re.sub(r'\s+', '', current))
                current = stripped
            else:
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
                'next':    {'type': 'ir.actions.client', 'tag': 'reload'},
            }
        }

    def _fix_warehouse_picking_types(self, warehouse):
        """
        Fix NULL locations on picking types after warehouse creation.
        Odoo sometimes leaves locations NULL when creating warehouses
        programmatically. This fills them using the warehouse's own
        stock location and the system supplier/customer locations.
        Only fills NULLs — preserves existing non-NULL locations.
        """
        # Get warehouse stock location — use lot_stock_id first, fallback to search
        stock_location = warehouse.lot_stock_id
        if not stock_location:
            stock_location = self.env['stock.location'].search([
                ('complete_name', '=', f"{warehouse.code}/Stock"),
                ('usage',         '=', 'internal'),
            ], limit=1)
        if not stock_location:
            return  # Cannot fix without stock location

        supplier_location = self.env['stock.location'].search([
            ('usage', '=', 'supplier'),
        ], limit=1)

        customer_location = self.env['stock.location'].search([
            ('usage', '=', 'customer'),
        ], limit=1)

        for pt in warehouse.picking_type_ids:
            vals = {}
            if pt.code == 'incoming':
                if not pt.default_location_src_id and supplier_location:
                    vals['default_location_src_id'] = supplier_location.id
                if not pt.default_location_dest_id and stock_location:
                    vals['default_location_dest_id'] = stock_location.id
            elif pt.code == 'outgoing':
                if not pt.default_location_src_id and stock_location:
                    vals['default_location_src_id'] = stock_location.id
                if not pt.default_location_dest_id and customer_location:
                    vals['default_location_dest_id'] = customer_location.id
            elif pt.code == 'internal':
                if not pt.default_location_src_id and stock_location:
                    vals['default_location_src_id'] = stock_location.id
                if not pt.default_location_dest_id and stock_location:
                    vals['default_location_dest_id'] = stock_location.id
            if vals:
                pt.write(vals)


# ══════════════════════════════════════════════════════════════════════════════
# Duplicate confirmation wizard
# ══════════════════════════════════════════════════════════════════════════════

class ImportArticleDuplicateWizard(models.TransientModel):
    _name        = 'import.article.duplicate.wizard'
    _description = 'Duplicate Article Confirmation'

    duplicate_info = fields.Text(
        string='Duplicates Found',
        readonly=True,
    )
    duplicate_ids = fields.Text(
        string='Duplicate Record IDs',
        readonly=True,
    )
    action_ids = fields.Text(
        string='Action Record IDs',
        readonly=True,
    )

    def action_confirm_import(self):
        """User confirmed — import ALL records including duplicates"""
        active_ids = [int(i) for i in self.action_ids.split(',') if i.strip()]
        self.env['import.article'].with_context(
            active_ids=active_ids,
            skip_duplicate_check=True,
        ).action_import_article()
        return {'type': 'ir.actions.act_window_close'}

    def action_cancel_import(self):
        """User cancelled — skip duplicates, import only non-duplicate records"""
        active_ids    = [int(i) for i in self.action_ids.split(',') if i.strip()]
        duplicate_ids = [int(i) for i in self.duplicate_ids.split(',') if i.strip()]

        non_duplicate_ids = [i for i in active_ids if i not in duplicate_ids]

        if non_duplicate_ids:
            self.env['import.article'].with_context(
                active_ids=non_duplicate_ids,
                skip_duplicate_check=True,
            ).action_import_article()

        return {'type': 'ir.actions.act_window_close'}


# ══════════════════════════════════════════════════════════════════════════════
# Import Article
# ══════════════════════════════════════════════════════════════════════════════

class ImportArticle(models.TransientModel):
    _name        = 'import.article'
    _description = 'Import Article'
    _inherit     = ['import.mixin']

    def _get_next_article_sequence(self):
        last = self.env['app.article'].search(
            [('sequence', 'like', 'P%')],
            order='sequence desc',
            limit=1
        )
        if not last or not last.sequence:
            return 'P0001'
        try:
            numeric_part = ''.join(filter(str.isdigit, last.sequence))
            if not numeric_part:
                return 'P0001'
            num = int(numeric_part) + 1
            return f'P{num:04d}'
        except (ValueError, IndexError):
            return 'P0001'

    def action_import_article(self):
        active_ids     = self.env.context.get('active_ids', [])
        skip_dup_check = self.env.context.get('skip_duplicate_check', False)
        records        = self.env['app.article'].browse(active_ids)

        if not records:
            raise UserError("No records selected.")

        # ── Duplicate detection ───────────────────────────────────────────────
        if not skip_dup_check:
            duplicates     = []
            duplicate_info = []

            for record in records:
                if record.is_validate:
                    continue
                if not record.barcode:
                    continue

                existing = self.env['product.product'].search([
                    ('default_code', '=', record.barcode.strip()),
                ], limit=1)

                if not existing:
                    continue

                same_template = existing.product_tmpl_id
                if same_template.name != record.nom:
                    continue

                ptav       = existing.product_template_attribute_value_ids
                color_vals = ptav.filtered(
                    lambda p: p.attribute_id.name == 'Color'
                ).mapped('product_attribute_value_id.name')
                size_vals  = ptav.filtered(
                    lambda p: p.attribute_id.name == 'Size'
                ).mapped('product_attribute_value_id.name')

                color_match = not record.couleur or \
                              str(record.couleur).strip() in color_vals
                size_match  = not record.taille  or \
                              str(record.taille).strip() in size_vals

                if color_match and size_match:
                    duplicates.append(record.id)
                    duplicate_info.append(
                        f"• [{record.barcode}] {record.nom} "
                        f"| couleur={record.couleur or '-'} "
                        f"| taille={record.taille or '-'}"
                    )

            if duplicates:
                info_text = (
                    f"⚠️ {len(duplicates)} produit(s) existent déjà dans Odoo "
                    f"avec le même code-barres, nom, couleur et taille :\n\n"
                    + "\n".join(duplicate_info)
                    + "\n\n✅ Confirmer = importer quand même (mise à jour)\n"
                    + "❌ Ignorer = ignorer les doublons, importer le reste"
                )
                wizard = self.env['import.article.duplicate.wizard'].create({
                    'duplicate_info': info_text,
                    'duplicate_ids':  ','.join(str(i) for i in duplicates),
                    'action_ids':     ','.join(str(i) for i in active_ids),
                })
                return {
                    'type':      'ir.actions.act_window',
                    'res_model': 'import.article.duplicate.wizard',
                    'res_id':    wizard.id,
                    'view_mode': 'form',
                    'target':    'new',
                    'name':      '⚠️ Doublons détectés',
                }

        # ── Normal import flow ────────────────────────────────────────────────
        errors        = []
        success_count = 0

        for record in records:
            if record.is_validate:
                continue

            try:
                with self.env.cr.savepoint():

                    # ── Category ──────────────────────────────────────────────
                    def find_category_by_path(path):
                        if not path:
                            return False
                        segments = [s.strip() for s in path.split('/') if s.strip()]
                        if not segments:
                            return False

                        category = self.env['product.category'].search(
                            [('complete_name', '=', path.strip())], limit=1
                        )
                        if category:
                            return category

                        all_cats = self.env['product.category'].search(
                            [('name', '=', segments[-1])]
                        )
                        for cat in all_cats:
                            cn = cat.complete_name or ''
                            if cn.endswith(' / ' + path.strip()):
                                return cat

                        firsts = self.env['product.category'].search(
                            [('name', '=', segments[0])]
                        )
                        for first in firsts:
                            parent_id = first.id
                            category  = first
                            found     = True
                            for segment in segments[1:]:
                                category = self.env['product.category'].search([
                                    ('name',      '=', segment),
                                    ('parent_id', '=', parent_id),
                                ], limit=1)
                                if not category:
                                    found = False
                                    break
                                parent_id = category.id
                            if found and category:
                                return category

                        return False

                    category = find_category_by_path(record.categorie_nom_complet)
                    if not category:
                        errors.append(
                            f"[{record.nom}] Catégorie introuvable : '{record.categorie_nom_complet}'"
                        )
                        continue

                    # ── Tax (optional) ────────────────────────────────────────
                    tax_name = False
                    if record.tva:
                        tax_name = self.env['account.tax'].search(
                            [('amount', '=', record.tva)], limit=1
                        )
                        if not tax_name:
                            errors.append(
                                f"[{record.nom}] Taxe introuvable : {record.tva}%"
                            )
                            continue

                    # ── Barcode duplicate check ───────────────────────────────
                    if record.barcode:
                        existing_barcode = self.env['product.product'].search([
                            ('default_code', '=', record.barcode.strip()),
                        ], limit=1)
                        if existing_barcode:
                            same_template = self.env['product.template'].search([
                                ('name',     '=', record.nom),
                                ('categ_id', '=', category.id),
                            ], limit=1)
                            if same_template and \
                               existing_barcode.product_tmpl_id.id == same_template.id:
                                record.write({
                                    'is_product':    True,
                                    'is_barcode':    True,
                                    'date_creation': fields.Datetime.now(),
                                    'is_validate':   True,
                                })
                                success_count += 1
                                continue
                            else:
                                errors.append(
                                    f"[{record.nom}] Code-barres '{record.barcode}' "
                                    f"déjà utilisé par '{existing_barcode.display_name}'."
                                )
                                continue

                    # ── Attribute helpers ─────────────────────────────────────
                    def get_or_create_attribute(name):
                        attr = self.env['product.attribute'].search(
                            [('name', '=', name)], limit=1
                        )
                        if not attr:
                            attr = self.env['product.attribute'].create({'name': name})
                        return attr

                    def get_or_create_attribute_value(attribute, value):
                        if not value:
                            return False
                        str_value = str(value).strip()
                        val = self.env['product.attribute.value'].search([
                            ('name',         '=', str_value),
                            ('attribute_id', '=', attribute.id)
                        ], limit=1)
                        if not val:
                            val = self.env['product.attribute.value'].create({
                                'name':         str_value,
                                'attribute_id': attribute.id,
                            })
                        return val

                    couleur_attribute = get_or_create_attribute('Color')
                    size_attribute    = get_or_create_attribute('Size')

                    couleur_value = get_or_create_attribute_value(
                        couleur_attribute, record.couleur
                    )
                    size_value = get_or_create_attribute_value(
                        size_attribute, record.taille
                    )

                    has_variants = bool(couleur_value or size_value)

                    # ── Product template — find or create ─────────────────────
                    existing_template = self.env['product.template'].search([
                        ('name',     '=', record.nom),
                        ('categ_id', '=', category.id),
                    ], limit=1)

                    if not existing_template:
                        template_vals = {
                            'name':                  record.nom,
                            'detailed_type':         'product',
                            'categ_id':              category.id,
                            'expense_policy':        'cost',
                            'list_price':            record.sales_price or 0,
                            'standard_price':        record.prix_achat  or 0,
                            'taxes_id':              [(6, 0, [tax_name.id])] if tax_name else [(6, 0, [])],
                            'x_studio_item_id':      record.x_studio_item_id      or '',
                            'x_studio_marque':       record.x_studio_marque       or '',
                            'x_studio_hs_code':      record.x_studio_hs_code      or '',
                            'x_studio_origine_pays': record.x_studio_origine_pays or '',
                            'x_studio_composition':  record.x_studio_composition  or '',
                        }

                        attr_line_vals = []
                        if couleur_value:
                            attr_line_vals.append((0, 0, {
                                'attribute_id': couleur_attribute.id,
                                'value_ids':    [(4, couleur_value.id)],
                            }))
                        if size_value:
                            attr_line_vals.append((0, 0, {
                                'attribute_id': size_attribute.id,
                                'value_ids':    [(4, size_value.id)],
                            }))
                        if attr_line_vals:
                            template_vals['attribute_line_ids'] = attr_line_vals

                        existing_template = self.env['product.template'].create(template_vals)

                    else:
                        existing_template.write({
                            'x_studio_item_id':      record.x_studio_item_id      or existing_template.x_studio_item_id,
                            'x_studio_marque':       record.x_studio_marque       or existing_template.x_studio_marque,
                            'x_studio_hs_code':      record.x_studio_hs_code      or existing_template.x_studio_hs_code,
                            'x_studio_origine_pays': record.x_studio_origine_pays or existing_template.x_studio_origine_pays,
                            'x_studio_composition':  record.x_studio_composition  or existing_template.x_studio_composition,
                        })

                        if couleur_value:
                            line = self.env['product.template.attribute.line'].search([
                                ('product_tmpl_id', '=', existing_template.id),
                                ('attribute_id',    '=', couleur_attribute.id),
                            ], limit=1)
                            if line:
                                if couleur_value.id not in line.value_ids.ids:
                                    line.write({'value_ids': [(4, couleur_value.id)]})
                            else:
                                self.env['product.template.attribute.line'].create({
                                    'product_tmpl_id': existing_template.id,
                                    'attribute_id':    couleur_attribute.id,
                                    'value_ids':       [(4, couleur_value.id)],
                                })

                        if size_value:
                            line = self.env['product.template.attribute.line'].search([
                                ('product_tmpl_id', '=', existing_template.id),
                                ('attribute_id',    '=', size_attribute.id),
                            ], limit=1)
                            if line:
                                if size_value.id not in line.value_ids.ids:
                                    line.write({'value_ids': [(4, size_value.id)]})
                            else:
                                self.env['product.template.attribute.line'].create({
                                    'product_tmpl_id': existing_template.id,
                                    'attribute_id':    size_attribute.id,
                                    'value_ids':       [(4, size_value.id)],
                                })

                    # ── Find variant ──────────────────────────────────────────
                    variant      = False
                    target_color = str(record.couleur).strip() if record.couleur else None
                    target_size  = str(record.taille).strip()  if record.taille  else None

                    if has_variants:
                        for v in existing_template.product_variant_ids:
                            ptav       = v.product_template_attribute_value_ids
                            color_vals = ptav.filtered(
                                lambda p: p.attribute_id.id == couleur_attribute.id
                            ).mapped('product_attribute_value_id.name')
                            size_vals  = ptav.filtered(
                                lambda p: p.attribute_id.id == size_attribute.id
                            ).mapped('product_attribute_value_id.name')

                            match_col = not target_color or target_color in color_vals
                            match_siz = not target_size  or target_size  in size_vals

                            if match_col and match_siz:
                                variant = v
                                break

                        if not variant:
                            errors.append(
                                f"[{record.nom}] Variante introuvable pour "
                                f"couleur='{target_color}' taille='{target_size}'."
                            )
                            continue
                    else:
                        variant = existing_template.product_variant_id
                        if not variant:
                            errors.append(f"[{record.nom}] Aucune variante trouvée.")
                            continue

                    # ── Update variant ────────────────────────────────────────
                    variant_vals = {
                        'default_code':   record.barcode,
                        'barcode':        record.barcode,
                        'standard_price': record.prix_achat or 0,
                        'weight':         record.poids_net  or 0,
                    }
                    if record.x_studio_image1:
                        urls = self._parse_image_urls(record.x_studio_image1)
                        if urls:
                            variant_vals['x_studio_image1'] = ';'.join(urls)
                    variant.write(variant_vals)

                    # ── Images on template (simple products only) ─────────────
                    if not has_variants and record.x_studio_image1:
                        urls = self._parse_image_urls(record.x_studio_image1)
                        if urls:
                            cleaned = "\n".join(urls)
                            if record.x_studio_image1 != cleaned:
                                record.write({'x_studio_image1': cleaned})
                            if not existing_template.image_1920:
                                image_data = self._url_to_b64(urls[0])
                                if image_data:
                                    existing_template.write({'image_1920': image_data})

                    record.write({
                        'is_product':    True,
                        'is_barcode':    True,
                        'date_creation': fields.Datetime.now(),
                        'is_validate':   True,
                        'sequence':      self._get_next_article_sequence(),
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

    def _get_next_categorie_sequence(self):
        last = self.env['app.categorie'].search(
            [('sequence', 'like', 'C%')],
            order='sequence desc',
            limit=1
        )
        if not last or not last.sequence:
            return 'C0001'
        try:
            numeric_part = ''.join(filter(str.isdigit, last.sequence))
            if not numeric_part:
                return 'C0001'
            num = int(numeric_part) + 1
            return f'C{num:04d}'
        except (ValueError, IndexError):
            return 'C0001'

    def action_import_categorie(self):
        active_ids = self.env.context.get('active_ids', [])
        records    = self.env['app.categorie'].browse(active_ids)

        if not records:
            raise UserError("Aucun enregistrement sélectionné.")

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

        errors        = []
        success_count = 0

        for record in records:
            if record.is_validate:
                continue

            try:
                category_list = [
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
                            'name':                                   category_name,
                            'parent_id':                              parent_id,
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
                    'sequence':      self._get_next_categorie_sequence(),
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

    def _get_next_facture_sequence(self):
        last = self.env['app.facture'].search(
            [('sequence', 'like', 'F%')],
            order='sequence desc',
            limit=1
        )
        if not last or not last.sequence:
            return 'F0001'
        try:
            numeric_part = ''.join(filter(str.isdigit, last.sequence))
            if not numeric_part:
                return 'F0001'
            num = int(numeric_part) + 1
            return f'F{num:04d}'
        except (ValueError, IndexError):
            return 'F0001'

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
                with self.env.cr.savepoint():

                    # ── Check warehouse exists ────────────────────────────────
                    if not record.entrepot_dest:
                        errors.append(f"[{record.description}] Entrepôt destination manquant.")
                        continue

                    warehouse = self.env['stock.warehouse'].search([
                        ('code', '=', record.entrepot_dest.strip().upper()),
                    ], limit=1)
                    if not warehouse:
                        warehouse = self.env['stock.warehouse'].search([
                            ('name', 'ilike', record.entrepot_dest.strip()),
                        ], limit=1)
                    if not warehouse:
                        errors.append(
                            f"[{record.description}] Entrepôt introuvable : "
                            f"'{record.entrepot_dest}' — "
                            f"vérifiez que l'entrepôt existe dans Odoo."
                        )
                        continue

                    # ── Check barcode exists ──────────────────────────────────
                    if not record.barcode:
                        errors.append(f"[{record.description}] Code-barres manquant.")
                        continue

                    product = self.env['product.product'].search([
                        '|',
                        ('default_code', '=', record.barcode.strip()),
                        ('barcode',      '=', record.barcode.strip()),
                    ], limit=1)
                    if not product:
                        errors.append(
                            f"[{record.description}] Code-barres '{record.barcode}' "
                            f"introuvable dans Odoo."
                        )
                        continue

                    # ── Find incoming picking type ────────────────────────────
                    picking_type = self.env['stock.picking.type'].search([
                        ('warehouse_id', '=', warehouse.id),
                        ('code',         '=', 'incoming'),
                    ], limit=1)
                    if not picking_type:
                        errors.append(
                            f"[{record.description}] Aucun type de réception trouvé "
                            f"pour l'entrepôt '{warehouse.name}'."
                        )
                        continue

                    # ── Find or create partner ────────────────────────────────
                    partner = False
                    if record.fournisseur_fact:
                        partner = self.env['res.partner'].search(
                            [('name', '=', record.fournisseur_fact)], limit=1
                        )
                        if not partner:
                            partner = self.env['res.partner'].create({
                                'name':          record.fournisseur_fact,
                                'supplier_rank': 1,
                            })

                    # ── Currency ──────────────────────────────────────────────
                    currency = False
                    if record.currency:
                        currency = self.env['res.currency'].search([
                            ('name',   '=',  record.currency.strip().upper()),
                            ('active', 'in', [True, False]),
                        ], limit=1)
                    if not currency:
                        currency = self.env.company.currency_id

                    # ── Find or create RFQ ────────────────────────────────────
                    rfq = self.env['purchase.order'].search([
                        ('partner_id', '=', partner.id if partner else False),
                        ('origin',     '=', record.num_dossier_import),
                        ('state',      '=', 'draft'),
                    ], limit=1)

                    if not rfq:
                        rfq = self.env['purchase.order'].create({
                            'partner_id':      partner.id if partner else False,
                            'picking_type_id': picking_type.id,
                            'origin':          record.num_dossier_import,
                            'currency_id':     currency.id if currency else False,
                            'date_planned':    record.date_prev or fields.Date.today(),
                        })

                    line_name = (
                        f"[{record.package}] {product.display_name}"
                        if record.package
                        else product.display_name
                    )
                    rfq.write({
                        'order_line': [(0, 0, {
                            'product_id':  product.id,
                            'product_qty': record.qty_prv   or 1.0,
                            'price_unit':  record.prix_achat or 0.0,
                            'name':        line_name,
                        })]
                    })

                    record.write({
                        'is_validate':   True,
                        'date_creation': fields.Datetime.now(),
                        'sequence':      self._get_next_facture_sequence(),
                    })
                    success_count += 1

            except Exception as e:
                errors.append(
                    f"[{record.description or record.barcode}] "
                    f"Erreur inattendue : {str(e)}"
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

    def _get_next_sequence(self):
        last = self.env['app.prix'].search(
            [('sequence', 'like', 'LP%')],
            order='sequence desc',
            limit=1
        )
        if not last or not last.sequence:
            return 'LP0001'
        try:
            numeric_part = ''.join(filter(str.isdigit, last.sequence))
            if not numeric_part:
                return 'LP0001'
            num = int(numeric_part) + 1
            return f'LP{num:04d}'
        except (ValueError, IndexError):
            return 'LP0001'

    def action_import_prix(self):
        active_ids = self.env.context.get('active_ids', [])
        records    = self.env['app.prix'].browse(active_ids)

        if not records:
            raise UserError("Aucun enregistrement sélectionné.")

        errors        = []
        success_count = 0
        today         = fields.Date.today()

        for record in records:
            if record.is_validate:
                continue

            try:
                # ── Groupe de prix — find or create ───────────────────────────
                if not record.groupe_de_prix:
                    errors.append(
                        f"[{record.code_barre or record.reference_article}] "
                        f"Groupe de prix manquant."
                    )
                    continue

                pricelist = self.env['product.pricelist'].search(
                    [('name', 'ilike', record.groupe_de_prix)], limit=1
                )
                if not pricelist:
                    pricelist = self.env['product.pricelist'].create({
                        'name':        record.groupe_de_prix,
                        'currency_id': self.env.company.currency_id.id,
                    })

                # ── Barcode ───────────────────────────────────────────────────
                if not record.code_barre:
                    errors.append(
                        f"[{record.reference_article}] Code-barres manquant."
                    )
                    continue

                product = self.env['product.product'].search(
                    ['|',
                     ('default_code', '=', record.code_barre),
                     ('barcode',      '=', record.code_barre)],
                    limit=1
                )
                if not product:
                    errors.append(
                        f"[{record.code_barre}] Code-barres '{record.code_barre}' "
                        f"introuvable dans Odoo."
                    )
                    continue

                # ── Date validation ───────────────────────────────────────────
                if not record.date_du:
                    errors.append(
                        f"[{record.code_barre}] Date Du manquante."
                    )
                    continue

                if not record.date_au:
                    errors.append(
                        f"[{record.code_barre}] Date Au manquante."
                    )
                    continue

                if record.date_du < today:
                    errors.append(
                        f"[{record.code_barre}] Date Du ({record.date_du}) "
                        f"est antérieure à aujourd'hui ({today})."
                    )
                    continue

                if record.date_au <= record.date_du:
                    errors.append(
                        f"[{record.code_barre}] Date Au ({record.date_au}) "
                        f"doit être supérieure à Date Du ({record.date_du})."
                    )
                    continue

                # ── Expire existing overlapping price rule ────────────────────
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

                # ── Create pricelist item ─────────────────────────────────────
                self.env['product.pricelist.item'].create({
                    'applied_on':    '0_product_variant',
                    'pricelist_id':  pricelist.id,
                    'product_id':    product.id,
                    'fixed_price':   record.prix_de_vente,
                    'compute_price': 'fixed',
                    'min_quantity':  record.quantite_min or 1,
                    'date_start':    record.date_du,
                    'date_end':      record.date_au,
                })

                record.write({
                    'is_validate':   True,
                    'date_creation': fields.Datetime.now(),
                    'sequence':      self._get_next_sequence(),
                })
                success_count += 1

            except Exception as e:
                errors.append(
                    f"[{record.code_barre or record.reference_article}] "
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

        def find_location(path):
            if not path:
                return False
            return self.env['stock.location'].search([
                ('complete_name', '=', path.strip()),
                ('usage', 'in',  ['internal', 'view']),
            ], order='id asc', limit=1) or False

        for record in records:
            if record.is_validate:
                continue

            try:
                with self.env.cr.savepoint():

                    # ── Check source location exists ──────────────────────────
                    if not record.emplacement_origine:
                        errors.append(f"[{record.barcode}] Emplacement d'origine manquant.")
                        continue

                    location_src = find_location(record.emplacement_origine)
                    if not location_src:
                        errors.append(
                            f"[{record.barcode}] Emplacement d'origine introuvable : "
                            f"'{record.emplacement_origine}'"
                        )
                        continue

                    # ── Check destination location exists ─────────────────────
                    if not record.emplacement_destination:
                        errors.append(f"[{record.barcode}] Emplacement destination manquant.")
                        continue

                    location_dest = find_location(record.emplacement_destination)
                    if not location_dest:
                        errors.append(
                            f"[{record.barcode}] Emplacement destination introuvable : "
                            f"'{record.emplacement_destination}'"
                        )
                        continue

                    # ── Check barcode exists ──────────────────────────────────
                    if not record.barcode:
                        errors.append(f"[{record.description}] Code-barres manquant.")
                        continue

                    product = self.env['product.product'].search([
                        '|',
                        ('default_code', '=', record.barcode.strip()),
                        ('barcode',      '=', record.barcode.strip()),
                    ], limit=1)
                    if not product:
                        errors.append(
                            f"[{record.barcode}] Code-barres '{record.barcode}' "
                            f"introuvable dans Odoo."
                        )
                        continue

                    # ── Check product has stock in source location ─────────────
                    location_ids = self.env['stock.location'].search([
                        ('id',    'child_of', location_src.id),
                        ('usage', '=',        'internal'),
                    ]).ids

                    quants        = self.env['stock.quant'].search([
                        ('product_id',  '=',  product.id),
                        ('location_id', 'in', location_ids),
                    ])
                    available_qty = sum(quants.mapped('quantity'))
                    reserved_qty  = sum(quants.mapped('reserved_quantity'))
                    free_qty      = available_qty - reserved_qty

                    if record.demande > free_qty:
                        errors.append(
                            f"[{record.barcode}] Stock insuffisant à "
                            f"'{location_src.complete_name}' : "
                            f"demande={record.demande}, "
                            f"disponible={free_qty} "
                            f"(total={available_qty}, réservé={reserved_qty})"
                        )
                        continue

                    # ── Find picking type ─────────────────────────────────────
                    wh_code      = record.emplacement_origine.split('/')[0].strip()
                    warehouse    = self.env['stock.warehouse'].search(
                        [('code', '=', wh_code)], limit=1
                    )
                    picking_type = False
                    if warehouse:
                        picking_type = self.env['stock.picking.type'].search([
                            ('warehouse_id', '=', warehouse.id),
                            ('code',         '=', 'internal'),
                        ], limit=1)
                    if not picking_type:
                        picking_type = self.env['stock.picking.type'].search(
                            [('code', '=', 'internal')], limit=1
                        )
                    if not picking_type:
                        errors.append(f"[{record.barcode}] Aucun type d'opération interne trouvé.")
                        continue

                    # ── Create picking and validate ───────────────────────────
                    partner = False
                    if record.contact:
                        partner = self.env['res.partner'].search(
                            [('name', '=', record.contact)], limit=1
                        )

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
                            'scheduled_date':   record.derniere_importation or fields.Datetime.now(),
                        })

                    self.env['stock.move'].create({
                        'name':             product.display_name,
                        'picking_id':       picking.id,
                        'product_id':       product.id,
                        'product_uom_qty':  record.demande,
                        'product_uom':      product.uom_id.id,
                        'location_id':      location_src.id,
                        'location_dest_id': location_dest.id,
                    })

                    if picking.state == 'draft':
                        picking.action_confirm()

                    if picking.state in ['confirmed', 'waiting']:
                        picking.action_assign()

                    for move in picking.move_ids:
                        qty_field = 'quantity' if 'quantity' in move._fields else 'quantity_done'
                        move.write({qty_field: move.product_uom_qty})

                    picking.with_context(
                        skip_backorder=True,
                        skip_immediate=True,
                    ).button_validate()

                    record.write({
                        'is_validate':          True,
                        'derniere_importation': fields.Datetime.now(),
                    })
                    success_count += 1

            except Exception as e:
                errors.append(
                    f"[{record.barcode or record.description}] "
                    f"Erreur inattendue : {str(e)}"
                )
                continue

        return self._return_summary(success_count, errors)