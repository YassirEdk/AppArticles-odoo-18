from odoo import models, fields, api


class AppCategorie(models.Model):
    _name        = 'app.categorie'
    _description = 'App Categorie'
    _rec_name    = 'sous_categor'

    # ── Identity ──────────────────────────────────────────────────────────────
    marque = fields.Char(string='Marque')
    gender = fields.Char(string='Gender')
    gender_categ_id = fields.Many2one(
        'product.category', string='Gender Category',
        help='Odoo category for the Gender level — if set, used directly during import.',
    )
    type = fields.Char(string='TYPE')
    type_categ_id = fields.Many2one(
        'product.category', string='Type Category',
        help='Odoo category for the Type level — if set, used directly during import.',
    )
    sous_categor = fields.Char(string='Sous Category')
    sous_categ_id = fields.Many2one(
        'product.category', string='Sous-Catégorie (Odoo)',
        help='Odoo leaf category — if set, used directly during import.',
    )

    # ── Hierarchy levels ──────────────────────────────────────────────────────
    niveau_2 = fields.Char(string='Niveau 2')
    niveau_2_categ_id = fields.Many2one('product.category', string='Niveau 2 Category')
    niveau_3 = fields.Char(string='Niveau 3')
    niveau_3_categ_id = fields.Many2one('product.category', string='Niveau 3 Category')
    niveau_4 = fields.Char(string='Niveau 4')
    niveau_4_categ_id = fields.Many2one('product.category', string='Niveau 4 Category')
    niveau_5 = fields.Char(string='Niveau 5')
    niveau_5_categ_id = fields.Many2one('product.category', string='Niveau 5 Category')
    niveau_6 = fields.Char(string='Niveau 6')
    niveau_6_categ_id = fields.Many2one('product.category', string='Niveau 6 Category')

    # ── Dates ─────────────────────────────────────────────────────────────────
    date_creation = fields.Datetime(string='Date Création')

    # ── Flags ─────────────────────────────────────────────────────────────────
    is_validate = fields.Boolean(string='IsValidate')

    # ── Reference ─────────────────────────────────────────────────────────────
    sequence = fields.Char(string='Sequence', copy=False, index=True)

    # ── Description ───────────────────────────────────────────────────────────
    description = fields.Char(string='Description')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('date_creation'):
                vals['date_creation'] = fields.Datetime.now()
        return super().create(vals_list)

    def action_match_odoo_categories(self):
        """Walk the name hierarchy and auto-fill *_categ_id Many2one fields."""
        Cat = self.env['product.category']
        matched = skipped = 0

        for record in self:
            vals = {}
            parent_id = None

            for name_field, categ_field in [
                ('gender',       'gender_categ_id'),
                ('type',         'type_categ_id'),
                ('sous_categor', 'sous_categ_id'),
                ('niveau_2',     'niveau_2_categ_id'),
                ('niveau_3',     'niveau_3_categ_id'),
                ('niveau_4',     'niveau_4_categ_id'),
                ('niveau_5',     'niveau_5_categ_id'),
                ('niveau_6',     'niveau_6_categ_id'),
            ]:
                name = getattr(record, name_field, None)
                if not name:
                    continue
                cat = Cat.search(
                    [('name', '=', name), ('parent_id', '=', parent_id)], limit=1)
                if cat:
                    vals[categ_field] = cat.id
                    parent_id = cat.id
                else:
                    # Try without parent constraint (looser match)
                    cat = Cat.search([('name', '=', name)], limit=1)
                    if cat:
                        vals[categ_field] = cat.id
                        parent_id = cat.id

            if vals:
                record.write(vals)
                matched += 1
            else:
                skipped += 1

        msg = f"{matched} enregistrement(s) mis à jour."
        if skipped:
            msg += f" {skipped} sans correspondance (vérifiez les noms)."
        return {
            'type': 'ir.actions.client',
            'tag':  'display_notification',
            'params': {
                'title':   'Correspondance terminée',
                'message': msg,
                'type':    'success' if not skipped else 'warning',
                'sticky':  bool(skipped),
            },
        }
