from odoo import models, fields, api


class AppArticle(models.Model):
    _name = 'app.article'
    _description = 'App Article'
    _rec_name = 'nom'

    # ── Identifiers ─────────────────────────────────────────────────────────
    barcode = fields.Char(
        string='Barcode',
        help='Product barcode (BARCODE)',
    )
    article_id = fields.Integer(
        string='ID',
        help='Internal numeric identifier (ID)',
    )
    itemid = fields.Char(
        string='Item ID',
        help='Item reference code (ITEMID)',
    )

    # ── Classification ───────────────────────────────────────────────────────
    categorie_nom_complet = fields.Char(
        string='Category Full Name',
        help='Full category path, e.g. Women / Clothing / Dresses',
    )
    style = fields.Char(
        string='Style',
        help='Style code (Style)',
    )
    libelle_style = fields.Char(
        string='Style Label',
        help='Style display label (Libellé Style)',
    )
    sequence = fields.Integer(
        string='Sequence',
        help='Display / sort order (Séquence)',
    )

    # ── Product identity ─────────────────────────────────────────────────────
    nom = fields.Char(
        string='Name',
        required=True,
        help='Product name (Nom)',
    )
    marque = fields.Char(
        string='Brand',
        help='Brand / Marque',
    )
    description = fields.Text(
        string='Description (FR)',
        help='French description (Description)',
    )
    description_en = fields.Text(
        string='Description (EN)',
        help='English description (Description.1)',
    )

    # ── Variant attributes ───────────────────────────────────────────────────
    couleur = fields.Char(
        string='Colour Code',
        help='Internal colour code (Couleur)',
    )
    libelle_couleur = fields.Char(
        string='Colour Label',
        help='Colour display label (Libellé Couleur)',
    )
    taille = fields.Char(
        string='Size',
        help='Size value (Taille)',
    )
    libelle_taille = fields.Char(
        string='Size Label',
        help='Size display label (Libellé taille)',
    )
    composition = fields.Char(
        string='Composition',
        help='Material composition (Composition)',
    )
    poids_net = fields.Float(
        string='Net Weight (g)',
        digits=(10, 3),
        help='Net weight in grams (poids net)',
    )

    # ── Origin & supply chain ────────────────────────────────────────────────
    origine = fields.Char(
        string='Origin (Country)',
        help='Country of origin (Origine ( Pays))',
    )
    hs_code_origine = fields.Char(
        string='HS Code Origin',
        help='Harmonised tariff code (HS CODE Origine)',
    )
    fournisseur = fields.Char(
        string='Supplier',
        help='Supplier name (Fournisseur)',
    )
    lot_fabrication = fields.Char(
        string='Production Lot',
        help='Manufacturing batch / lot (Lot de fabrication)',
    )

    # ── Commercial ───────────────────────────────────────────────────────────
    prix_achat = fields.Float(
        string='Purchase Price',
        digits=(10, 2),
        help='Purchase price (Prix Achat)',
    )
    sales_price = fields.Float(
        string='Sales Price',
        digits=(10, 2),
        help='Selling price (SalesPrice)',
    )
    currency_code = fields.Char(
        string='Currency Code',
        help='ISO currency code (CURRENCYCODE)',
    )
    tva = fields.Float(
        string='VAT (%)',
        digits=(5, 2),
        help='VAT rate percentage (TVA)',
    )
    purchunit = fields.Char(
        string='Purchase Unit',
        help='Unit of measure for purchasing (PURCHUNIT)',
    )

    # ── Dates ────────────────────────────────────────────────────────────────
    date_creation = fields.Date(
        string='Creation Date',
        help='Record creation date (Date Création)',
    )
    dlc = fields.Date(
        string='DLC',
        help='Use-by / expiry date (DLC)',
    )

    # ── Flags ────────────────────────────────────────────────────────────────
    is_barcode = fields.Boolean(
        string='Has Barcode',
        help='Flag: barcode present (IsBarCode)',
    )
    is_product = fields.Boolean(
        string='Is Product',
        help='Flag: is a sellable product (IsProduct)',
    )
    is_validate = fields.Boolean(
        string='Is Validated',
        help='Flag: record has been validated (IsValidate)',
    )

    # ── Images ───────────────────────────────────────────────────────────────
    image_url = fields.Text(
        string='Image URLs',
        help='One URL per line. First URL is used as preview. All URLs are synced to PrestaShop.',
    )
    image_preview = fields.Html(
        string='Image Preview',
        compute='_compute_image_preview',
        sanitize=False,
        store=False,
        help='Preview of the first image URL.',
    )

    # ── Computed fields ──────────────────────────────────────────────────────
    @api.depends('image_url')
    def _compute_image_preview(self):
        for rec in self:
            if rec.image_url:
                first_url = next(
                    (u.strip() for u in rec.image_url.splitlines() if u.strip()),
                    None,
                )
                if first_url:
                    rec.image_preview = (
                        '<img src="%s" loading="lazy" style="max-height:120px;'
                        'max-width:200px;object-fit:contain;" />' % first_url
                    )
                else:
                    rec.image_preview = ''
            else:
                rec.image_preview = ''

    def get_all_image_urls(self):
        """Returns a list of all image URLs for PrestaShop sync."""
        self.ensure_one()
        if not self.image_url:
            return []
        return [u.strip() for u in self.image_url.splitlines() if u.strip()]