from odoo import models, fields, api


class AppCategorie(models.Model):
    _name        = 'app.categorie'
    _description = 'App Categorie'
    _rec_name    = 'sous_categor'

    # ── Identity ──────────────────────────────────────────────────────────────
    marque = fields.Char(string='Marque')
    gender = fields.Char(string='Gender')
    type = fields.Char(string='TYPE')
    sous_categor = fields.Char(string='Sous Category')
    # ── Hierarchy levels ──────────────────────────────────────────────────────
    niveau_2 = fields.Char(string='Niveau 2')
    niveau_3 = fields.Char(string='Niveau 3')
    niveau_4 = fields.Char(string='Niveau 4')
    niveau_5 = fields.Char(string='Niveau 5')
    niveau_6 = fields.Char(string='Niveau 6')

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
