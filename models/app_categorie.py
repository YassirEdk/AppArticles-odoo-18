<<<<<<< HEAD
from odoo import models, fields, api


class AppCategorie(models.Model):
    _name        = 'app.categorie'
    _description = 'App Categorie'
    _rec_name    = 'sous_categor'

    # ── Identity ──────────────────────────────────────────────────────────────
=======
from odoo import models, fields


class AppCategorie(models.Model):
    _name = 'app.categorie'
    _description = 'App Categorie'
    _rec_name = 'sous_categor'

    # ── Identity ─────────────────────────────────────────────────────────────
>>>>>>> d73611f92587a30e9f2d9161045ea32225056521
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

<<<<<<< HEAD
    # ── Hierarchy levels ──────────────────────────────────────────────────────
=======
    # ── Hierarchy levels ─────────────────────────────────────────────────────
>>>>>>> d73611f92587a30e9f2d9161045ea32225056521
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

<<<<<<< HEAD
    # ── Dates ─────────────────────────────────────────────────────────────────
=======
    # ── Dates ────────────────────────────────────────────────────────────────
>>>>>>> d73611f92587a30e9f2d9161045ea32225056521
    date_creation = fields.Datetime(
        string='Date Création',
        help='Record creation date',
    )

<<<<<<< HEAD
    # ── Flags ─────────────────────────────────────────────────────────────────
=======
    # ── Flags ────────────────────────────────────────────────────────────────
>>>>>>> d73611f92587a30e9f2d9161045ea32225056521
    is_validate = fields.Boolean(
        string='IsValidate',
        help='Validation flag',
    )

<<<<<<< HEAD
    # ── Description ───────────────────────────────────────────────────────────
=======
    # ── Description ──────────────────────────────────────────────────────────
>>>>>>> d73611f92587a30e9f2d9161045ea32225056521
    description = fields.Char(
        string='Description',
        help='Short description or import note',
    )
<<<<<<< HEAD

    # ── ORM override — always stamp date_creation on creation ─────────────────
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('date_creation'):
                vals['date_creation'] = fields.Datetime.now()
        return super().create(vals_list)
=======
>>>>>>> d73611f92587a30e9f2d9161045ea32225056521
