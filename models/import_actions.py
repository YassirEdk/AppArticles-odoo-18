from odoo import models, fields
from odoo.exceptions import UserError
import datetime
import base64
import re
import requests
import logging
import json
import uuid as _uuid

_logger = logging.getLogger(__name__)

ARTICLE_BATCH_SIZE  = 30
CATEGORIE_BATCH_SIZE = 50
FACTURE_BATCH_SIZE  = 50
TRANSFER_BATCH_SIZE = 50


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
        stock_location = warehouse.lot_stock_id
        if not stock_location:
            stock_location = self.env['stock.location'].search([
                ('complete_name', '=', f"{warehouse.code}/Stock"),
                ('usage', '=', 'internal'),
            ], limit=1)
        if not stock_location:
            return
        supplier_location = self.env['stock.location'].search([('usage', '=', 'supplier')], limit=1)
        customer_location = self.env['stock.location'].search([('usage', '=', 'customer')], limit=1)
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
# Helper: queue dispatch functions
# ══════════════════════════════════════════════════════════════════════════════

def _normalize_cat_path(path):
    """Normalize a category path: trim spaces and ensure ' / ' as separator."""
    return ' / '.join(p.strip() for p in path.split('/') if p.strip())


def _find_category(env, raw_path):
    """
    Find a product.category by its full path, tolerating common mismatches:
      - extra/missing spaces around '/'
      - missing or present root 'All' prefix
      - case differences
    Returns the category record or False.
    """
    if not raw_path:
        return False

    normalized = _normalize_cat_path(raw_path)

    # 1. Exact match as stored in the record
    cat = env['product.category'].search([('complete_name', '=', normalized)], limit=1)
    if cat:
        return cat

    # 2. Odoo prepends the root name (usually "All") — try with it
    cat = env['product.category'].search([('complete_name', '=', f'All / {normalized}')], limit=1)
    if cat:
        return cat

    # 3. Record already has "All / " prefix — try without it
    if normalized.lower().startswith('all / '):
        cat = env['product.category'].search(
            [('complete_name', '=', normalized[6:])], limit=1)
        if cat:
            return cat

    # 4. Case-insensitive fallback (guards against capitalisation differences)
    candidates = env['product.category'].search(
        [('complete_name', 'ilike', normalized.split('/')[-1].strip())],
    )
    for candidate in candidates:
        if _normalize_cat_path(candidate.complete_name).lower() == normalized.lower():
            return candidate
        if _normalize_cat_path(candidate.complete_name).lower() == f'all / {normalized}'.lower():
            return candidate

    return False


def _dispatch_jobs(env, model_name, record_ids, batch_size, job_method, label):
    total       = len(record_ids)
    batches     = (total + batch_size - 1) // batch_size
    tracker_key = _create_tracker(env, label, batches)
    for i in range(0, total, batch_size):
        batch_ids = record_ids[i:i + batch_size]
        batch_num = (i // batch_size) + 1
        getattr(
            env[model_name].browse(batch_ids).with_delay(
                description=f"{label} (Batch {batch_num}/{batches})"
            ),
            job_method
        )(tracker_key)
    _logger.info(f"[{label}] {batches} batch(es) queued for {total} records (tracker={tracker_key}).")
    return batches


def _queued_notification(total, batches):
    return {
        'type': 'ir.actions.client',
        'tag':  'display_notification',
        'params': {
            'title':   'Import démarré !',
            'message': (
                f'{total} enregistrement(s) en attente dans {batches} job(s). '
                f'Vérifiez Queue Jobs pour le suivi.'
            ),
            'type':   'success',
            'sticky': True,
        }
    }


def _error_notification(message):
    return {
        'type': 'ir.actions.client',
        'tag':  'display_notification',
        'params': {
            'title':   'Erreur',
            'message': message,
            'type':    'danger',
            'sticky':  True,
        }
    }


def _bus_notify(registry, partner_id, title, message, notif_type='danger', sticky=True):
    """Send a bus.bus notification in its own cursor so it survives any rollback."""
    try:
        with registry.cursor() as cr2:
            from odoo import api, SUPERUSER_ID
            env2 = api.Environment(cr2, SUPERUSER_ID, {})
            partner = env2['res.partner'].browse(partner_id)
            env2['bus.bus']._sendone(
                partner,
                'simple_notification',
                {'title': title, 'message': message, 'type': notif_type, 'sticky': sticky},
            )
            cr2.commit()
    except Exception:
        _logger.exception("[_bus_notify] Could not send bus notification")


# ── Batch completion tracker ──────────────────────────────────────────────────

def _create_tracker(env, label, total_batches):
    """Store a batch progress counter in ir.config_parameter. Returns the unique key."""
    key = f"import.batch.{_uuid.uuid4().hex}"
    data = {
        'label':      label,
        'total':      total_batches,
        'done':       0,
        'failed':     0,
        'notified':   False,
        'partner_id': env.user.partner_id.id,
    }
    env['ir.config_parameter'].sudo().set_param(key, json.dumps(data))
    return key


def _tracker_increment(cr, key, success):
    """Atomically increment done/failed counter. Returns data dict after update, or None."""
    cr.execute(
        "SELECT id, value FROM ir_config_parameter WHERE key = %s FOR UPDATE",
        [key],
    )
    row = cr.fetchone()
    if not row:
        return None
    param_id, value_json = row
    data = json.loads(value_json)
    if success:
        data['done'] += 1
    else:
        data['failed'] += 1
    cr.execute(
        "UPDATE ir_config_parameter SET value = %s WHERE id = %s",
        [json.dumps(data), param_id],
    )
    return data, param_id


def _maybe_cleanup_tracker(cr, param_id, data):
    """Delete the tracker row if all batches have finished."""
    if data['done'] + data['failed'] >= data['total']:
        cr.execute("DELETE FROM ir_config_parameter WHERE id = %s", [param_id])
        return True
    return False


def _finish_batch_success(env, tracker_key):
    """Call at the end of a successful batch (inside the main job transaction)."""
    if not tracker_key:
        return
    try:
        result = _tracker_increment(env.cr, tracker_key, success=True)
        if not result:
            return
        data, param_id = result
        if _maybe_cleanup_tracker(env.cr, param_id, data) and not data['notified']:
            done   = data['done']
            failed = data['failed']
            label  = data['label']
            if failed == 0:
                title   = f"{label} — Terminé !"
                message = f"Tous les {done} batch(es) ont été importés avec succès."
                ntype   = 'success'
            elif done == 0:
                title   = f"{label} — Échec total"
                message = f"Tous les {failed} batch(es) ont échoué. Vérifiez Queue Jobs."
                ntype   = 'danger'
            else:
                title   = f"{label} — Terminé avec erreurs"
                message = (f"{done} batch(es) réussi(s), {failed} batch(es) échoué(s). "
                           "Vérifiez Queue Jobs pour les détails.")
                ntype   = 'warning'
            _bus_notify(env.registry, data['partner_id'], title, message,
                        notif_type=ntype, sticky=True)
    except Exception:
        _logger.exception("[_finish_batch_success] Error updating tracker")


def _finish_batch_failure(env, tracker_key, failure_title, failure_message):
    """Call before raising in a failed batch. Uses a separate cursor (survives rollback)."""
    try:
        with env.registry.cursor() as cr2:
            # 1. Send per-batch failure notification
            from odoo import api, SUPERUSER_ID
            env2 = api.Environment(cr2, SUPERUSER_ID, {})
            partner_id = env.user.partner_id.id
            env2['bus.bus']._sendone(
                env2['res.partner'].browse(partner_id),
                'simple_notification',
                {'title': failure_title, 'message': failure_message,
                 'type': 'danger', 'sticky': True},
            )
            # 2. Update tracker
            if tracker_key:
                result = _tracker_increment(cr2, tracker_key, success=False)
                if result:
                    data, param_id = result
                    if _maybe_cleanup_tracker(cr2, param_id, data) and not data['notified']:
                        done   = data['done']
                        failed = data['failed']
                        label  = data['label']
                        if done == 0:
                            title   = f"{label} — Échec total"
                            message = f"Tous les {failed} batch(es) ont échoué."
                            ntype   = 'danger'
                        else:
                            title   = f"{label} — Terminé avec erreurs"
                            message = (f"{done} batch(es) réussi(s), {failed} batch(es) échoué(s). "
                                       "Vérifiez Queue Jobs pour les détails.")
                            ntype   = 'warning'
                        env2['bus.bus']._sendone(
                            env2['res.partner'].browse(data['partner_id']),
                            'simple_notification',
                            {'title': title, 'message': message,
                             'type': ntype, 'sticky': True},
                        )
            cr2.commit()
    except Exception:
        _logger.exception("[_finish_batch_failure] Error")


# ══════════════════════════════════════════════════════════════════════════════
# ARTICLES
# ══════════════════════════════════════════════════════════════════════════════

class ImportArticleDuplicateWizard(models.TransientModel):
    _name        = 'import.article.duplicate.wizard'
    _description = 'Duplicate Article Confirmation'

    duplicate_info = fields.Text(string='Duplicates Found', readonly=True)
    duplicate_ids  = fields.Text(string='Duplicate Record IDs', readonly=True)
    action_ids     = fields.Text(string='Action Record IDs', readonly=True)

    def action_confirm_import(self):
        active_ids = [int(i) for i in self.action_ids.split(',') if i.strip()]
        pending    = self.env['app.article'].browse(active_ids).filtered(lambda r: not r.is_validate)
        if pending:
            batches = _dispatch_jobs(
                self.env, 'app.article', pending.ids,
                ARTICLE_BATCH_SIZE, '_job_import_articles_batch', 'Import Articles',
            )
        return {'type': 'ir.actions.act_window_close'}

    def action_cancel_import(self):
        active_ids    = [int(i) for i in self.action_ids.split(',') if i.strip()]
        duplicate_ids = {int(i) for i in self.duplicate_ids.split(',') if i.strip()}
        non_dup_ids   = [i for i in active_ids if i not in duplicate_ids]
        if non_dup_ids:
            pending = self.env['app.article'].browse(non_dup_ids).filtered(lambda r: not r.is_validate)
            if pending:
                _dispatch_jobs(
                    self.env, 'app.article', pending.ids,
                    ARTICLE_BATCH_SIZE, '_job_import_articles_batch', 'Import Articles',
                )
        return {'type': 'ir.actions.act_window_close'}


class ImportArticle(models.TransientModel):
    _name        = 'import.article'
    _description = 'Import Article'
    _inherit     = ['import.mixin']

    def _get_next_article_sequence(self):
        last = self.env['app.article'].search(
            [('sequence', 'like', 'P%')], order='sequence desc', limit=1)
        if not last or not last.sequence:
            return 'P0001'
        try:
            numeric_part = ''.join(filter(str.isdigit, last.sequence))
            if not numeric_part:
                return 'P0001'
            return f'P{int(numeric_part) + 1:04d}'
        except (ValueError, IndexError):
            return 'P0001'

    def action_import_article(self):
        active_ids     = self.env.context.get('active_ids', [])
        skip_dup_check = self.env.context.get('skip_duplicate_check', False)
        records        = self.env['app.article'].browse(active_ids)

        if not records:
            return _error_notification("Aucun enregistrement sélectionné.")

        pending = records.filtered(lambda r: not r.is_validate)

        # ── Duplicate detection (synchronous) ────────────────────────────────
        if not skip_dup_check:
            duplicates     = []
            duplicate_info = []
            for record in pending:
                if not record.barcode:
                    continue
                existing = self.env['product.product'].search([
                    ('default_code', '=', record.barcode.strip())], limit=1)
                if not existing:
                    continue
                same_template   = existing.product_tmpl_id
                same_by_item_id = (record.x_studio_item_id and
                    same_template.x_studio_item_id == record.x_studio_item_id.strip())
                same_by_name    = same_template.name == record.nom
                if not same_by_item_id and not same_by_name:
                    continue
                ptav       = existing.product_template_attribute_value_ids
                color_vals = ptav.filtered(lambda p: p.attribute_id.name == 'Color').mapped('product_attribute_value_id.name')
                size_vals  = ptav.filtered(lambda p: p.attribute_id.name == 'Size').mapped('product_attribute_value_id.name')
                color_match = not record.couleur or str(record.couleur).strip() in color_vals
                size_match  = not record.taille  or str(record.taille).strip()  in size_vals
                if color_match and size_match:
                    duplicates.append(record.id)
                    duplicate_info.append(
                        f"• [{record.barcode}] {record.nom} "
                        f"| couleur={record.couleur or '-'} | taille={record.taille or '-'}")

            if duplicates:
                info_text = (
                    f"⚠️ {len(duplicates)} produit(s) existent déjà dans Odoo :\n\n"
                    + "\n".join(duplicate_info)
                    + "\n\n✅ Confirmer = importer quand même (mise à jour)\n"
                    + "❌ Ignorer = ignorer les doublons, importer le reste")
                wizard = self.env['import.article.duplicate.wizard'].create({
                    'duplicate_info': info_text,
                    'duplicate_ids':  ','.join(str(i) for i in duplicates),
                    'action_ids':     ','.join(str(i) for i in active_ids),
                })
                return {
                    'type': 'ir.actions.act_window', 'res_model': 'import.article.duplicate.wizard',
                    'res_id': wizard.id, 'view_mode': 'form', 'target': 'new',
                    'name': '⚠️ Doublons détectés'}

        if not pending:
            return _error_notification("Tous les enregistrements sélectionnés sont déjà validés.")

        batches = _dispatch_jobs(
            self.env, 'app.article', pending.ids,
            ARTICLE_BATCH_SIZE, '_job_import_articles_batch', 'Import Articles',
        )
        return _queued_notification(len(pending), batches)


class AppArticleImportJobs(models.Model):
    _inherit = 'app.article'

    def _job_import_articles_batch(self, tracker_key=None):
        """Background job: import this batch of app.article records into Odoo products."""
        import_model    = self.env['import.article']
        errors          = []
        success_count   = 0
        touched_templates = {}

        for record in self:
            if record.is_validate:
                continue
            name = record.nom
            try:
                # Category — ID first, name path as fallback
                category = record.categ_id or _find_category(self.env, record.categorie_nom_complet)
                if not category:
                    errors.append(f"[{name}] Catégorie introuvable : '{record.categorie_nom_complet}'")
                    continue

                # Tax
                tax_name = False
                if record.tva:
                    tax_name = self.env['account.tax'].search([('amount', '=', record.tva)], limit=1)
                    if not tax_name:
                        errors.append(f"[{name}] Taxe introuvable : {record.tva}%")
                        continue

                # Barcode duplicate check
                if record.barcode:
                    existing_barcode = self.env['product.product'].search([
                        ('default_code', '=', record.barcode.strip())], limit=1)
                    if existing_barcode:
                        same_by_item_id = (record.x_studio_item_id and
                            existing_barcode.product_tmpl_id.x_studio_item_id == record.x_studio_item_id.strip())
                        same_by_name = (
                            existing_barcode.product_tmpl_id.name == record.nom and
                            existing_barcode.product_tmpl_id.categ_id.id == category.id)
                        if same_by_item_id or same_by_name:
                            record.write({'is_product': True, 'is_barcode': True,
                                'date_creation': fields.Datetime.now(), 'is_validate': True})
                            success_count += 1
                            continue
                        else:
                            errors.append(f"[{name}] Code-barres '{record.barcode}' "
                                f"déjà utilisé par '{existing_barcode.display_name}'.")
                            continue

                # Attributes
                def get_or_create_attribute(attr_name):
                    attr = self.env['product.attribute'].search([('name', '=', attr_name)], limit=1)
                    if not attr:
                        attr = self.env['product.attribute'].create({'name': attr_name})
                    return attr

                def get_or_create_attribute_value(attribute, value):
                    if not value:
                        return False
                    str_value = str(value).strip()
                    val = self.env['product.attribute.value'].search([
                        ('name', '=', str_value), ('attribute_id', '=', attribute.id)], limit=1)
                    if not val:
                        val = self.env['product.attribute.value'].create(
                            {'name': str_value, 'attribute_id': attribute.id})
                    return val

                couleur_attribute = get_or_create_attribute('Color')
                size_attribute    = get_or_create_attribute('Size')
                couleur_value     = get_or_create_attribute_value(couleur_attribute, record.couleur)
                size_value        = get_or_create_attribute_value(size_attribute, record.taille)
                has_variants      = bool(couleur_value or size_value)

                # Find or create template
                existing_template = False
                if record.x_studio_item_id:
                    existing_template = self.env['product.template'].search([
                        ('x_studio_item_id', '=', record.x_studio_item_id.strip())], limit=1)
                if not existing_template:
                    existing_template = self.env['product.template'].search([
                        ('name', '=', record.nom), ('categ_id', '=', category.id)], limit=1)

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
                        attr_line_vals.append((0, 0, {'attribute_id': couleur_attribute.id, 'value_ids': [(4, couleur_value.id)]}))
                    if size_value:
                        attr_line_vals.append((0, 0, {'attribute_id': size_attribute.id, 'value_ids': [(4, size_value.id)]}))
                    if attr_line_vals:
                        template_vals['attribute_line_ids'] = attr_line_vals
                    existing_template = self.env['product.template'].sudo().create(template_vals)
                else:
                    update_vals = {}
                    for f in ['x_studio_item_id', 'x_studio_marque', 'x_studio_hs_code',
                              'x_studio_origine_pays', 'x_studio_composition']:
                        if getattr(record, f, None) and not getattr(existing_template, f, None):
                            update_vals[f] = getattr(record, f)
                    if update_vals:
                        existing_template.sudo().write(update_vals)

                    if couleur_value:
                        line = self.env['product.template.attribute.line'].search([
                            ('product_tmpl_id', '=', existing_template.id),
                            ('attribute_id', '=', couleur_attribute.id)], limit=1)
                        if line:
                            if couleur_value.id not in line.value_ids.ids:
                                line.sudo().write({'value_ids': [(4, couleur_value.id)]})
                        else:
                            self.env['product.template.attribute.line'].sudo().create({
                                'product_tmpl_id': existing_template.id,
                                'attribute_id': couleur_attribute.id,
                                'value_ids': [(4, couleur_value.id)]})

                    if size_value:
                        line = self.env['product.template.attribute.line'].search([
                            ('product_tmpl_id', '=', existing_template.id),
                            ('attribute_id', '=', size_attribute.id)], limit=1)
                        if line:
                            if size_value.id not in line.value_ids.ids:
                                line.sudo().write({'value_ids': [(4, size_value.id)]})
                        else:
                            self.env['product.template.attribute.line'].sudo().create({
                                'product_tmpl_id': existing_template.id,
                                'attribute_id': size_attribute.id,
                                'value_ids': [(4, size_value.id)]})

                key = (record.x_studio_item_id or '').strip() or record.nom
                touched_templates[existing_template.id] = key

                # Find variant by color + size
                variant      = False
                target_color = str(record.couleur).strip() if record.couleur else None
                target_size  = str(record.taille).strip()  if record.taille  else None

                if has_variants:
                    for v in existing_template.product_variant_ids:
                        ptav       = v.product_template_attribute_value_ids
                        color_vals = ptav.filtered(lambda p: p.attribute_id.id == couleur_attribute.id).mapped('product_attribute_value_id.name')
                        size_vals  = ptav.filtered(lambda p: p.attribute_id.id == size_attribute.id).mapped('product_attribute_value_id.name')
                        match_col  = not target_color or target_color in color_vals
                        match_siz  = not target_size  or target_size  in size_vals
                        if match_col and match_siz:
                            variant = v
                            break
                    if not variant:
                        errors.append(f"[{name}] Variante introuvable pour "
                            f"couleur='{target_color}' taille='{target_size}'.")
                        continue
                else:
                    variant = existing_template.product_variant_id
                    if not variant:
                        errors.append(f"[{name}] Aucune variante trouvée.")
                        continue

                # Update variant
                variant_vals = {
                    'default_code':   record.barcode,
                    'barcode':        record.barcode,
                    'standard_price': record.prix_achat or 0,
                    'weight':         record.poids_net  or 0,
                }
                if record.x_studio_image1:
                    urls = import_model._parse_image_urls(record.x_studio_image1)
                    if urls:
                        variant_vals['x_studio_image1'] = ';'.join(urls)
                variant.sudo().write(variant_vals)

                if not has_variants and record.x_studio_image1:
                    urls = import_model._parse_image_urls(record.x_studio_image1)
                    if urls:
                        cleaned = "\n".join(urls)
                        if record.x_studio_image1 != cleaned:
                            record.write({'x_studio_image1': cleaned})
                        if not existing_template.image_1920:
                            image_data = import_model._url_to_b64(urls[0])
                            if image_data:
                                existing_template.sudo().write({'image_1920': image_data})

                record.write({
                    'is_product':     True,
                    'is_barcode':     True,
                    'date_creation':  fields.Datetime.now(),
                    'is_validate':    True,
                    'sequence':       import_model._get_next_article_sequence(),
                })
                success_count += 1

            except Exception as e:
                errors.append(f"[{name}] Erreur inattendue : {str(e)}")
                _logger.exception(f"[IMPORT ARTICLES] Error processing '{name}'")

        # Post-import cleanup: delete auto-generated variants with no barcode
        for tmpl_id in touched_templates:
            try:
                tmpl = self.env['product.template'].browse(tmpl_id)
                for variant in list(tmpl.product_variant_ids):
                    if not variant.default_code:
                        try:
                            variant.sudo().unlink()
                        except Exception:
                            pass
            except Exception:
                pass

        _logger.info(
            f"[IMPORT ARTICLES] Batch done — Success: {success_count}, Errors: {len(errors)}"
        )
        if errors:
            error_summary = "\n".join(errors)
            _logger.warning(f"[IMPORT ARTICLES] Errors:\n{error_summary}")
            _finish_batch_failure(
                self.env,
                tracker_key,
                f"Import Articles — {len(errors)} erreur(s)",
                f"{success_count} importé(s), {len(errors)} erreur(s) :\n{error_summary}",
            )
            raise UserError(
                f"Import Articles — {len(errors)} erreur(s) "
                f"({success_count} importé(s)) :\n\n{error_summary}"
            )
        _finish_batch_success(self.env, tracker_key)


# ══════════════════════════════════════════════════════════════════════════════
# CATEGORIES
# ══════════════════════════════════════════════════════════════════════════════

class ImportCategorie(models.TransientModel):
    _name        = 'import.categorie'
    _description = 'Import Categorie'
    _inherit     = ['import.mixin']

    def _get_next_categorie_sequence(self):
        last = self.env['app.categorie'].search(
            [('sequence', 'like', 'C%')], order='sequence desc', limit=1)
        if not last or not last.sequence:
            return 'C0001'
        try:
            numeric_part = ''.join(filter(str.isdigit, last.sequence))
            if not numeric_part:
                return 'C0001'
            return f'C{int(numeric_part) + 1:04d}'
        except (ValueError, IndexError):
            return 'C0001'

    def action_import_categorie(self):
        active_ids = self.env.context.get('active_ids', [])
        records    = self.env['app.categorie'].browse(active_ids)
        if not records:
            return _error_notification("Aucun enregistrement sélectionné.")

        pending = records.filtered(lambda r: not r.is_validate)
        if not pending:
            return _error_notification("Tous les enregistrements sélectionnés sont déjà validés.")

        batches = _dispatch_jobs(
            self.env, 'app.categorie', pending.ids,
            CATEGORIE_BATCH_SIZE, '_job_import_categories_batch', 'Import Categories',
        )
        return _queued_notification(len(pending), batches)


class AppCategorieImportJobs(models.Model):
    _inherit = 'app.categorie'

    def _job_import_categories_batch(self, tracker_key=None):
        """Background job: import this batch of app.categorie records into Odoo product categories."""
        import_model = self.env['import.categorie']

        def get_or_create_account(code, name, account_type):
            account = self.env['account.account'].search([('code', '=', code)], limit=1)
            if not account:
                account = self.env['account.account'].create(
                    {'code': code, 'name': name, 'account_type': account_type})
            return account

        def get_or_create_journal(name):
            journal = self.env['account.journal'].search([('name', '=', name)], limit=1)
            if not journal:
                journal = self.env['account.journal'].create(
                    {'name': name, 'type': 'general', 'code': 'VALST'})
            return journal

        stock_valuation_account = get_or_create_account('611400', 'Valorisation des stocks', 'expense')
        stock_input_account     = get_or_create_account('611200', 'Entrée stock', 'expense')
        stock_output_account    = get_or_create_account('311200', 'Sortie stock', 'asset_current')
        stock_journal           = get_or_create_journal('Valorisation des stocks')

        errors        = []
        success_count = 0

        cat_defaults = {
            'property_cost_method':                    'average',
            'property_valuation':                      'real_time',
            'property_stock_valuation_account_id':     stock_valuation_account.id,
            'property_stock_account_input_categ_id':   stock_input_account.id,
            'property_stock_account_output_categ_id':  stock_output_account.id,
            'property_stock_journal':                  stock_journal.id,
        }

        def get_or_create_category(name, categ_m2o, parent_id):
            """Find or create a product.category.

            Priority:
              1. Many2one field set → use it directly (Odoo ID lookup, no ambiguity)
              2. Name provided     → find by name + parent, create if missing
            """
            if categ_m2o:
                return categ_m2o.id
            if not name:
                return parent_id
            cat = self.env['product.category'].search(
                [('name', '=', name), ('parent_id', '=', parent_id)], limit=1)
            if cat:
                return cat.id
            new_cat = self.env['product.category'].create(
                dict(cat_defaults, name=name, parent_id=parent_id))
            return new_cat.id

        for record in self:
            if record.is_validate:
                continue
            try:
                # Walk the hierarchy; each level returns the new parent_id
                parent_id = None
                for name, categ_m2o in [
                    (record.gender,       record.gender_categ_id),
                    (record.type,         record.type_categ_id),
                    (record.sous_categor, record.sous_categ_id),
                    (record.niveau_2,     record.niveau_2_categ_id),
                    (record.niveau_3,     record.niveau_3_categ_id),
                    (record.niveau_4,     record.niveau_4_categ_id),
                    (record.niveau_5,     record.niveau_5_categ_id),
                    (record.niveau_6,     record.niveau_6_categ_id),
                ]:
                    if not name and not categ_m2o:
                        continue
                    parent_id = get_or_create_category(name, categ_m2o, parent_id)

                record.write({'is_validate': True, 'date_creation': fields.Datetime.now(),
                    'sequence': import_model._get_next_categorie_sequence()})
                success_count += 1
            except Exception as e:
                errors.append(f"[{record.sous_categor or record.marque}] Erreur inattendue : {str(e)}")
                _logger.exception(f"[IMPORT CATEGORIES] Error processing record {record.id}")

        _logger.info(
            f"[IMPORT CATEGORIES] Batch done — Success: {success_count}, Errors: {len(errors)}"
        )
        if errors:
            error_summary = "\n".join(errors)
            _logger.warning(f"[IMPORT CATEGORIES] Errors:\n{error_summary}")
            _finish_batch_failure(
                self.env,
                tracker_key,
                f"Import Catégories — {len(errors)} erreur(s)",
                f"{success_count} importé(s), {len(errors)} erreur(s) :\n{error_summary}",
            )
            raise UserError(
                f"Import Categories — {len(errors)} erreur(s) "
                f"({success_count} importé(s)) :\n\n{error_summary}"
            )
        _finish_batch_success(self.env, tracker_key)


# ══════════════════════════════════════════════════════════════════════════════
# FACTURES
# ══════════════════════════════════════════════════════════════════════════════

class ImportFacture(models.TransientModel):
    _name        = 'import.facture'
    _description = 'Import Facture'
    _inherit     = ['import.mixin']

    def _get_next_facture_sequence(self):
        last = self.env['app.facture'].search(
            [('sequence', 'like', 'F%')], order='sequence desc', limit=1)
        if not last or not last.sequence:
            return 'F0001'
        try:
            numeric_part = ''.join(filter(str.isdigit, last.sequence))
            if not numeric_part:
                return 'F0001'
            return f'F{int(numeric_part) + 1:04d}'
        except (ValueError, IndexError):
            return 'F0001'

    def action_import_facture(self):
        active_ids = self.env.context.get('active_ids', [])
        records    = self.env['app.facture'].browse(active_ids)
        if not records:
            return _error_notification("Aucun enregistrement sélectionné.")

        pending = records.filtered(lambda r: not r.is_validate)
        if not pending:
            return _error_notification("Tous les enregistrements sélectionnés sont déjà validés.")

        batches = _dispatch_jobs(
            self.env, 'app.facture', pending.ids,
            FACTURE_BATCH_SIZE, '_job_import_factures_batch', 'Import Factures',
        )
        return _queued_notification(len(pending), batches)


class AppFactureImportJobs(models.Model):
    _inherit = 'app.facture'

    def _job_import_factures_batch(self, tracker_key=None):
        """Background job: import this batch of app.facture records as purchase orders."""
        import_model  = self.env['import.facture']
        errors        = []
        success_count = 0

        for record in self:
            if record.is_validate:
                continue
            try:
                with self.env.cr.savepoint():
                    if not record.entrepot_dest:
                        errors.append(f"[{record.description}] Entrepôt destination manquant.")
                        continue
                    warehouse = self.env['stock.warehouse'].search(
                        [('code', '=', record.entrepot_dest.strip().upper())], limit=1)
                    if not warehouse:
                        warehouse = self.env['stock.warehouse'].search(
                            [('name', 'ilike', record.entrepot_dest.strip())], limit=1)
                    if not warehouse:
                        errors.append(f"[{record.description}] Entrepôt introuvable : '{record.entrepot_dest}'")
                        continue
                    if not record.barcode:
                        errors.append(f"[{record.description}] Code-barres manquant.")
                        continue
                    product = self.env['product.product'].search([
                        '|', ('default_code', '=', record.barcode.strip()),
                        ('barcode', '=', record.barcode.strip())], limit=1)
                    if not product:
                        errors.append(f"[{record.description}] Code-barres '{record.barcode}' introuvable dans Odoo.")
                        continue
                    picking_type = self.env['stock.picking.type'].search([
                        ('warehouse_id', '=', warehouse.id), ('code', '=', 'incoming')], limit=1)
                    if not picking_type:
                        errors.append(f"[{record.description}] Aucun type de réception trouvé pour '{warehouse.name}'.")
                        continue
                    if record.fournisseur_fact:
                        partner = self.env['res.partner'].search(
                            [('name', '=', record.fournisseur_fact)], limit=1)
                        if not partner:
                            partner = self.env['res.partner'].create(
                                {'name': record.fournisseur_fact, 'supplier_rank': 1})
                    else:
                        default_supplier_name = "Fournisseur Inconnu"
                        partner = self.env['res.partner'].search(
                            [('name', '=', default_supplier_name)], limit=1)
                        if not partner:
                            partner = self.env['res.partner'].create(
                                {'name': default_supplier_name, 'supplier_rank': 1})
                    currency = False
                    if record.currency:
                        currency = self.env['res.currency'].search([
                            ('name', '=', record.currency.strip().upper()),
                            ('active', 'in', [True, False])], limit=1)
                    if not currency:
                        currency = self.env.company.currency_id
                    rfq = self.env['purchase.order'].search([
                        ('partner_id', '=', partner.id if partner else False),
                        ('origin', '=', record.num_dossier_import),
                        ('state', '=', 'draft')], limit=1)
                    if not rfq:
                        rfq = self.env['purchase.order'].create({
                            'partner_id':      partner.id if partner else False,
                            'picking_type_id': picking_type.id,
                            'origin':          record.num_dossier_import,
                            'currency_id':     currency.id if currency else False,
                            'date_planned':    record.date_prev or fields.Date.today(),
                        })
                    line_name = (f"[{record.package}] {product.display_name}"
                        if record.package else product.display_name)
                    rfq.write({'order_line': [(0, 0, {
                        'product_id': product.id, 'product_qty': record.qty_prv or 1.0,
                        'price_unit': record.prix_achat or 0.0, 'name': line_name})]})
                    record.write({'is_validate': True, 'date_creation': fields.Datetime.now(),
                        'sequence': import_model._get_next_facture_sequence()})
                    success_count += 1
            except Exception as e:
                errors.append(f"[{record.description or record.barcode}] Erreur inattendue : {str(e)}")
                _logger.exception(f"[IMPORT FACTURES] Error processing record {record.id}")

        _logger.info(
            f"[IMPORT FACTURES] Batch done — Success: {success_count}, Errors: {len(errors)}"
        )
        if errors:
            error_summary = "\n".join(errors)
            _logger.warning(f"[IMPORT FACTURES] Errors:\n{error_summary}")
            _finish_batch_failure(
                self.env,
                tracker_key,
                f"Import Factures — {len(errors)} erreur(s)",
                f"{success_count} importé(s), {len(errors)} erreur(s) :\n{error_summary}",
            )
            raise UserError(
                f"Import Factures — {len(errors)} erreur(s) "
                f"({success_count} importé(s)) :\n\n{error_summary}"
            )
        _finish_batch_success(self.env, tracker_key)


# ══════════════════════════════════════════════════════════════════════════════
# PRIX  (unchanged — no queue_job)
# ══════════════════════════════════════════════════════════════════════════════

class ImportPrix(models.TransientModel):
    _name        = 'import.prix'
    _description = 'Import Prix'
    _inherit     = ['import.mixin']

    def _get_next_sequence(self):
        last = self.env['app.prix'].search(
            [('sequence', 'like', 'LP%')], order='sequence desc', limit=1)
        if not last or not last.sequence:
            return 'LP0001'
        try:
            numeric_part = ''.join(filter(str.isdigit, last.sequence))
            if not numeric_part:
                return 'LP0001'
            return f'LP{int(numeric_part) + 1:04d}'
        except (ValueError, IndexError):
            return 'LP0001'

    def action_import_prix(self):
        active_ids = self.env.context.get('active_ids', [])
        records    = self.env['app.prix'].browse(active_ids)
        if not records:
            return _error_notification("Aucun enregistrement sélectionné.")

        errors        = []
        success_count = 0
        today         = fields.Date.today()

        for record in records:
            if record.is_validate:
                continue
            try:
                if not record.groupe_de_prix:
                    errors.append(f"[{record.code_barre or record.reference_article}] Groupe de prix manquant.")
                    continue
                pricelist = self.env['product.pricelist'].search(
                    [('name', 'ilike', record.groupe_de_prix)], limit=1)
                if not pricelist:
                    pricelist = self.env['product.pricelist'].create(
                        {'name': record.groupe_de_prix, 'currency_id': self.env.company.currency_id.id})
                if not record.code_barre:
                    errors.append(f"[{record.reference_article}] Code-barres manquant.")
                    continue
                product = self.env['product.product'].search(
                    ['|', ('default_code', '=', record.code_barre),
                     ('barcode', '=', record.code_barre)], limit=1)
                if not product:
                    errors.append(f"[{record.code_barre}] Code-barres '{record.code_barre}' introuvable dans Odoo.")
                    continue
                if not record.date_du:
                    errors.append(f"[{record.code_barre}] Date Du manquante.")
                    continue
                if not record.date_au:
                    errors.append(f"[{record.code_barre}] Date Au manquante.")
                    continue
                if record.date_du < today:
                    errors.append(f"[{record.code_barre}] Date Du ({record.date_du}) est antérieure à aujourd'hui.")
                    continue
                if record.date_au <= record.date_du:
                    errors.append(f"[{record.code_barre}] Date Au doit être supérieure à Date Du.")
                    continue
                existing_item = self.env['product.pricelist.item'].search([
                    ('pricelist_id', '=', pricelist.id), ('product_id', '=', product.id),
                    ('date_end', '<=', record.date_du)], limit=1)
                if existing_item:
                    existing_item.write({'date_end': (
                        datetime.datetime.today() - datetime.timedelta(days=1)).date()})
                self.env['product.pricelist.item'].create({
                    'applied_on': '0_product_variant', 'pricelist_id': pricelist.id,
                    'product_id': product.id, 'fixed_price': record.prix_de_vente,
                    'compute_price': 'fixed', 'min_quantity': record.quantite_min or 1,
                    'date_start': record.date_du, 'date_end': record.date_au})
                record.write({'is_validate': True, 'date_creation': fields.Datetime.now(),
                    'sequence': self._get_next_sequence()})
                success_count += 1
            except Exception as e:
                errors.append(f"[{record.code_barre or record.reference_article}] Erreur inattendue : {str(e)}")
                continue

        return self._return_summary(success_count, errors)


# ══════════════════════════════════════════════════════════════════════════════
# TRANSFERS
# ══════════════════════════════════════════════════════════════════════════════

class ImportTransfer(models.TransientModel):
    _name        = 'import.transfer'
    _description = 'Import Transfer'
    _inherit     = ['import.mixin']

    def action_import_transfer(self):
        active_ids = self.env.context.get('active_ids', [])
        records    = self.env['app.transfer'].browse(active_ids)
        if not records:
            return _error_notification("Aucun enregistrement sélectionné.")

        pending = records.filtered(lambda r: not r.is_validate)
        if not pending:
            return _error_notification("Tous les enregistrements sélectionnés sont déjà validés.")

        batches = _dispatch_jobs(
            self.env, 'app.transfer', pending.ids,
            TRANSFER_BATCH_SIZE, '_job_import_transfers_batch', 'Import Transfers',
        )
        return _queued_notification(len(pending), batches)


class AppTransferImportJobs(models.Model):
    _inherit = 'app.transfer'

    def _job_import_transfers_batch(self, tracker_key=None):
        """Background job: import this batch of app.transfer records as stock pickings."""
        errors        = []
        success_count = 0

        def find_location(path):
            if not path:
                return False
            return self.env['stock.location'].search([
                ('complete_name', '=', path.strip()),
                ('usage', 'in', ['internal', 'view'])], order='id asc', limit=1) or False

        for record in self:
            if record.is_validate:
                continue
            try:
                with self.env.cr.savepoint():
                    if not record.emplacement_origine:
                        errors.append(f"[{record.barcode}] Emplacement d'origine manquant.")
                        continue
                    location_src = find_location(record.emplacement_origine)
                    if not location_src:
                        errors.append(f"[{record.barcode}] Emplacement d'origine introuvable : '{record.emplacement_origine}'")
                        continue
                    if not record.emplacement_destination:
                        errors.append(f"[{record.barcode}] Emplacement destination manquant.")
                        continue
                    location_dest = find_location(record.emplacement_destination)
                    if not location_dest:
                        errors.append(f"[{record.barcode}] Emplacement destination introuvable : '{record.emplacement_destination}'")
                        continue
                    if not record.barcode:
                        errors.append(f"[{record.description}] Code-barres manquant.")
                        continue
                    product = self.env['product.product'].search([
                        '|', ('default_code', '=', record.barcode.strip()),
                        ('barcode', '=', record.barcode.strip())], limit=1)
                    if not product:
                        errors.append(f"[{record.barcode}] Code-barres '{record.barcode}' introuvable dans Odoo.")
                        continue
                    location_ids  = self.env['stock.location'].search([
                        ('id', 'child_of', location_src.id), ('usage', '=', 'internal')]).ids
                    quants        = self.env['stock.quant'].search([
                        ('product_id', '=', product.id), ('location_id', 'in', location_ids)])
                    available_qty = sum(quants.mapped('quantity'))
                    reserved_qty  = sum(quants.mapped('reserved_quantity'))
                    free_qty      = available_qty - reserved_qty
                    if record.demande > free_qty:
                        errors.append(f"[{record.barcode}] Stock insuffisant : "
                            f"demande={record.demande}, disponible={free_qty}")
                        continue
                    wh_code      = record.emplacement_origine.split('/')[0].strip()
                    warehouse    = self.env['stock.warehouse'].search([('code', '=', wh_code)], limit=1)
                    picking_type = False
                    if warehouse:
                        picking_type = self.env['stock.picking.type'].search([
                            ('warehouse_id', '=', warehouse.id), ('code', '=', 'internal')], limit=1)
                    if not picking_type:
                        picking_type = self.env['stock.picking.type'].search(
                            [('code', '=', 'internal')], limit=1)
                    if not picking_type:
                        errors.append(f"[{record.barcode}] Aucun type d'opération interne trouvé.")
                        continue
                    partner = False
                    if record.contact:
                        partner = self.env['res.partner'].search(
                            [('name', '=', record.contact)], limit=1)
                    picking = False
                    if record.picking:
                        picking = self.env['stock.picking'].search([
                            ('name', '=', record.picking),
                            ('picking_type_id', '=', picking_type.id),
                            ('state', 'not in', ['done', 'cancel'])], limit=1)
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
                        'name': product.display_name, 'picking_id': picking.id,
                        'product_id': product.id, 'product_uom_qty': record.demande,
                        'product_uom': product.uom_id.id,
                        'location_id': location_src.id, 'location_dest_id': location_dest.id})
                    if picking.state == 'draft':
                        picking.action_confirm()
                    if picking.state in ['confirmed', 'waiting']:
                        picking.action_assign()
                    for move in picking.move_ids:
                        qty_field = 'quantity' if 'quantity' in move._fields else 'quantity_done'
                        move.write({qty_field: move.product_uom_qty})
                    picking.with_context(skip_backorder=True, skip_immediate=True).button_validate()
                    record.write({'is_validate': True, 'derniere_importation': fields.Datetime.now()})
                    success_count += 1
            except Exception as e:
                errors.append(f"[{record.barcode or record.description}] Erreur inattendue : {str(e)}")
                _logger.exception(f"[IMPORT TRANSFERS] Error processing record {record.id}")

        _logger.info(
            f"[IMPORT TRANSFERS] Batch done — Success: {success_count}, Errors: {len(errors)}"
        )
        if errors:
            error_summary = "\n".join(errors)
            _logger.warning(f"[IMPORT TRANSFERS] Errors:\n{error_summary}")
            _finish_batch_failure(
                self.env,
                tracker_key,
                f"Import Transferts — {len(errors)} erreur(s)",
                f"{success_count} importé(s), {len(errors)} erreur(s) :\n{error_summary}",
            )
            raise UserError(
                f"Import Transfers — {len(errors)} erreur(s) "
                f"({success_count} importé(s)) :\n\n{error_summary}"
            )
        _finish_batch_success(self.env, tracker_key)
