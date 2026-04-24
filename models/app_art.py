from odoo import models, fields, api
import re


class AppArticle(models.Model):
    _name        = 'app.article'
    _description = 'App Article'
    _rec_name    = 'nom'

    # ── Identifiers ──────────────────────────────────────────────────────────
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
        help='One URL per line. Normalized automatically on save.',
    )
    image_preview = fields.Html(
        string='Image Preview',
        compute='_compute_image_preview',
        sanitize=False,
        store=False,
        help='Preview of the first image URL.',
    )

    # ── URL parser ───────────────────────────────────────────────────────────

    @staticmethod
    def _parse_urls(raw):
        """
        Parse image URLs tolerating any separator or broken formatting:
          - Semicolon-separated:  url1;url2;url3
          - Newline-separated:    url1\\nurl2\\nurl3
          - Broken across lines:  https://\\noutletna/\\nimg/\\n1.jpg;url2
        Returns a list of clean, whitespace-free full URLs.
        """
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
                # New URL starting — flush previous if any
                if current:
                    urls.append(re.sub(r'\s+', '', current))
                current = stripped
            else:
                # Fragment — continuation of previous URL broken across lines
                current += stripped
        if current:
            urls.append(re.sub(r'\s+', '', current))
        return [u for u in urls if u]

    @staticmethod
    def _normalize(raw):
        """Parse and rejoin as clean newline-separated string."""
        return "\n".join(AppArticle._parse_urls(raw))

    # ── ORM overrides — normalize image_url BEFORE saving ────────────────────

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('image_url'):
                vals['image_url'] = AppArticle._normalize(vals['image_url'])
        return super().create(vals_list)

    def write(self, vals):
        if vals.get('image_url'):
            vals['image_url'] = AppArticle._normalize(vals['image_url'])
        return super().write(vals)

    # ── Computed fields ───────────────────────────────────────────────────────

    @api.depends('image_url')
    def _compute_image_preview(self):
        for rec in self:
            urls = AppArticle._parse_urls(rec.image_url)
            if urls:
                # Strip whitespace defensively in case field was set via direct SQL
                clean_url = re.sub(r'\s+', '', urls[0])
                rec.image_preview = (
                    '<img src="%s" loading="lazy" '
                    'style="max-height:120px;max-width:200px;object-fit:contain;" />'
                    % clean_url
                )
            else:
                rec.image_preview = ''

    def get_all_image_urls(self):
        """Returns a clean list of all image URLs. Used by PrestaShop sync."""
        self.ensure_one()
        return AppArticle._parse_urls(self.image_url)