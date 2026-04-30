from odoo import models, fields


class AppTransfer(models.Model):
    _name        = 'app.transfer'
    _description = 'App Transfer'
    _rec_name    = 'barcode'

    derniere_importation = fields.Datetime(
        string='Dernière importation',
    )
    contact = fields.Char(
        string='Contact',
    )
    picking = fields.Char(
        string='Picking',
    )
    emplacement_origine = fields.Char(
        string="Emplacement d'origine",
    )
    emplacement_destination = fields.Char(
        string='Emplacement de destination',
    )
    barcode = fields.Char(
        string='Barcode',
    )
    demande = fields.Float(
        string='Demande',
        digits=(10, 2),
    )
    is_validate = fields.Boolean(
        string='IsValidate',
    )
    description = fields.Char(
        string='Description',
    )