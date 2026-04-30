from odoo import models, fields, api


class AppCategorie(models.Model):
    _name        = 'app.categorie'
    _description = 'App Categorie'
    _rec_name    = 'sous_categor'

    # ── Identity ──────────────────────────────────────────────────────────────
    marque = fields.Char(
        string='Marque',
        help='Brand / Marque',
    )
    gender = fields.Char(
        string='Gender',
        help='Target gender (e.g. Women, Men, Kids)',
    )
    type = fields.Char(
        string='TYPE',
        help='Product type (e.g. Clothing, Accessories)',
    )
    sous_categor = fields.Char(
        string='Sous Categor',
        help='Sub-category (e.g. Dresses, Jeans)',
    )

    # ── Hierarchy levels ──────────────────────────────────────────────────────
    niveau_2 = fields.Char(
        string='Niveau 2',
        help='Category hierarchy level 2',
    )
    niveau_3 = fields.Char(
        string='Niveau 3',
        help='Category hierarchy level 3',
    )
    niveau_4 = fields.Char(
        string='Niveau 4',
        help='Category hierarchy level 4',
    )
    niveau_5 = fields.Char(
        string='Niveau 5',
        help='Category hierarchy level 5',
    )
    niveau_6 = fields.Char(
        string='Niveau 6',
        help='Category hierarchy level 6',
    )

    # ── Dates ─────────────────────────────────────────────────────────────────
    date_creation = fields.Datetime(
        string='Date Création',
        help='Record creation date',
    )

    # ── Flags ─────────────────────────────────────────────────────────────────
    is_validate = fields.Boolean(
        string='IsValidate',
        help='Validation flag',
    )

    # ── Reference ─────────────────────────────────────────────────────────────
    sequence = fields.Char(
        string='Sequence',
        help='Auto-generated sequence e.g. C0001',
        copy=False,
        index=True,
    )

    # ── Description ───────────────────────────────────────────────────────────
    description = fields.Char(
        string='Description',
        help='Short description or import note',
    )

    # ── ORM override — always stamp date_creation on creation ─────────────────
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('date_creation'):
                vals['date_creation'] = fields.Datetime.now()
        return super().create(vals_list)