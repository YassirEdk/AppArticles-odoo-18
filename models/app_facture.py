from odoo import models, fields, api


class AppFacture(models.Model):
    _name        = 'app.facture'
    _description = 'App Facture'
    _rec_name    = 'description'

    # ── Identifiers ──────────────────────────────────────────────────────────
    barcode = fields.Char(
        string='Barcode',
        help='Product barcode (Barcode)',
    )

    # ── Product ──────────────────────────────────────────────────────────────
    description = fields.Char(
        string='Description',
        help='Product description (Description)',
    )

    # ── Logistics ────────────────────────────────────────────────────────────
    entrepot_dest = fields.Char(
        string='Destination Warehouse',
        help='Destination warehouse (Entrepot Dest)',
    )
    package = fields.Char(
        string='Package',
        help='Package / picking reference (Package)',
    )
    num_dossier_import = fields.Char(
        string='Import Dossier No.',
        help='Import file number (Num Dossier Import)',
    )

    # ── Supplier ─────────────────────────────────────────────────────────────
    fournisseur_fact = fields.Char(
        string='Supplier Invoice',
        help='Supplier on invoice (Fournisseur Fact)',
    )

    # ── Commercial ───────────────────────────────────────────────────────────
    prix_achat = fields.Float(
        string="Purchase Price (PA)",
        digits=(10, 2),
        help="Purchase price (Prix d'achat ( PA))",
    )
    qty_prv = fields.Float(
        string='Qty Forecast',
        digits=(10, 3),
        help='Forecasted quantity (Qty Prv)',
    )
    currency = fields.Char(
        string='Currency',
        help='Currency code (Currency)',
    )

    # ── Dates ────────────────────────────────────────────────────────────────
    date_prev = fields.Date(
        string='Forecast Date',
        help='Expected / forecast date (Date Prev)',
    )
    date_creation = fields.Date(
        string='Creation Date',
        help='Record creation date (Date Création)',
    )

    # ── Misc ─────────────────────────────────────────────────────────────────
    sequence = fields.Integer(
        string='Sequence',
        help='Display order (Séquence)',
    )
    is_validate = fields.Boolean(
        string='Is Validated',
        help='Validation flag (IsValidate)',
    )

    # ── ORM override — always stamp date_creation on creation ─────────────────
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('date_creation'):
                vals['date_creation'] = fields.Date.today()
        return super().create(vals_list)