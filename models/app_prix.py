from odoo import models, fields


class AppPrix(models.Model):
    _name        = 'app.prix'
    _description = 'App Prix'
    _rec_name    = 'reference_article'

    date_creation = fields.Datetime(
        string='Date Création',
    )
    groupe_de_prix = fields.Char(
        string='Groupe de Prix',
    )
    reference_article = fields.Char(
        string='Reference Article',
    )
    code_barre = fields.Char(
        string='Code Barre',
    )
    date_du = fields.Date(
        string='Date Du',
    )
    date_au = fields.Date(
        string='Date Au',
    )
    prix_de_vente = fields.Float(
        string='Prix de Vente',
        digits=(10, 2),
    )
    quantite_min = fields.Integer(
        string='Quantité Minimale',
        default=1,
        help='Minimum quantity for this price rule',
    )
    currency = fields.Char(
        string='Currency',
    )
    is_validate = fields.Boolean(
        string='IsValidate',
    )
    description = fields.Char(
        string='Description',
    )
    sequence = fields.Char(
        string='Séquence',
        copy=False,
        index=True,
    )