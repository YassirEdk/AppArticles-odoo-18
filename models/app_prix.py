from odoo import models, fields


class AppPrix(models.Model):
    _name = 'app.prix'
    _description = 'App Prix'
    _rec_name = 'reference_article'

    date_creation = fields.Date(
        string='Date Créa...',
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
        string='Prix de Ve...',
        digits=(10, 2),
    )
    currency = fields.Char(
        string='Currency',
    )
    is_validate = fields.Boolean(
        string='IsVali...',
    )
    description = fields.Char(
        string='Description',
    )
    sequence = fields.Char(
        string='Séquence',
    )