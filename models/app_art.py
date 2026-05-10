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
        string='Article ID',
        help='Internal numeric identifier (ID)',
    )
    x_studio_item_id = fields.Char(
        string='Item ID',
        help='Item reference code (ITEMID)',
        copy=False,
        index=True,
    )

    # ── Sequence ──────────────────────────────────────────────────────────────
    sequence = fields.Char(
        string='Sequence',
        help='Auto-generated sequence e.g. P0001',
        copy=False,
        index=True,
    )

    # ── Classification ───────────────────────────────────────────────────────
    categorie_odoo_id = fields.Integer(
        string='Category ID',
        help='Integer ID of the product.category. Used during import to assign the category.',
    )
    categorie = fields.Many2one(
        'product.category', string='Category Full Name',
        compute='_compute_categorie', store=False,
    )

    @api.depends('categorie_odoo_id')
    def _compute_categorie(self):
        for rec in self:
            if rec.categorie_odoo_id:
                cat = self.env['product.category'].browse(rec.categorie_odoo_id)
                rec.categorie = cat if cat.exists() else False
            else:
                rec.categorie = False

    style = fields.Char(
        string='Style',
        help='Style code (Style)',
    )
    libelle_style = fields.Char(
        string='Style Label',
        help='Style display label (Libellé Style)',
    )

    # ── Product identity ─────────────────────────────────────────────────────
    nom = fields.Char(
        string='Name',
        required=True,
        help='Product name (Nom)',
    )
    x_studio_marque = fields.Char(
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
    x_studio_composition = fields.Char(
        string='Composition',
        help='Material composition (Composition)',
    )
    poids_net = fields.Float(
        string='Net Weight (g)',
        digits=(10, 3),
        help='Net weight in grams (poids net)',
    )

    # ── Origin & supply chain ────────────────────────────────────────────────
    x_studio_origine_pays = fields.Char(
        string='Origin (Country)',
        help='Country of origin (Origine ( Pays))',
    )
    x_studio_hs_code = fields.Char(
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
    date_creation = fields.Datetime(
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
    x_studio_image1 = fields.Text(
        string='Image URLs',
        help='One URL per line. Normalized automatically on save.',
        index=True,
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
                if current:
                    urls.append(re.sub(r'\s+', '', current))
                current = stripped
            else:
                current += stripped
        if current:
            urls.append(re.sub(r'\s+', '', current))
        return [u for u in urls if u]

    @staticmethod
    def _normalize(raw):
        return "\n".join(AppArticle._parse_urls(raw))

    # ── ORM overrides ─────────────────────────────────────────────────────────

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('x_studio_image1'):
                vals['x_studio_image1'] = AppArticle._normalize(vals['x_studio_image1'])
        return super().create(vals_list)

    def write(self, vals):
        if vals.get('x_studio_image1'):
            vals['x_studio_image1'] = AppArticle._normalize(vals['x_studio_image1'])
        return super().write(vals)

    # ── Computed fields ───────────────────────────────────────────────────────

    @api.depends('x_studio_image1')
    def _compute_image_preview(self):
        for rec in self:
            urls = AppArticle._parse_urls(rec.x_studio_image1)
            if urls:
                clean_url = re.sub(r'\s+', '', urls[0])
                rec.image_preview = (
                    '<img src="%s" loading="lazy" '
                    'style="max-height:120px;max-width:200px;object-fit:contain;" />'
                    % clean_url
                )
            else:
                rec.image_preview = ''

    def get_all_image_urls(self):
        """Returns a clean list of all image URLs."""
        self.ensure_one()
        return AppArticle._parse_urls(self.x_studio_image1)


# ══════════════════════════════════════════════════════════════════════════════
# product.template — extended fields
# ══════════════════════════════════════════════════════════════════════════════

class ProductTemplateAppArt(models.Model):
    _inherit = 'product.template'

    x_studio_item_id      = fields.Char(string='Item ID', copy=False, index=True)
    x_studio_marque       = fields.Char(string='Marque')
    x_studio_hs_code      = fields.Char(string='HS Code')
    x_studio_origine_pays = fields.Char(string='Origine Pays')
    x_studio_composition  = fields.Char(string='Composition')

    image_urls_display = fields.Text(
        string='Image URLs (all variants)',
        compute='_compute_image_urls_display',
        store=False,
    )

    def _compute_image_urls_display(self):
        for tmpl in self:
            urls = []
            for variant in tmpl.product_variant_ids:
                if variant.x_studio_image1:
                    for url in variant.x_studio_image1.split(';'):
                        url = url.strip()
                        if url and url not in urls:
                            urls.append(url)
            tmpl.image_urls_display = '\n'.join(urls) if urls else ''


# ══════════════════════════════════════════════════════════════════════════════
# product.product — extended fields
# ══════════════════════════════════════════════════════════════════════════════

class ProductProductAppArt(models.Model):
    _inherit = 'product.product'

    x_studio_image1 = fields.Text(
        string='Image URLs',
        index=True,
    )


# ══════════════════════════════════════════════════════════════════════════════
# product.category — show Odoo ID in list view
# ══════════════════════════════════════════════════════════════════════════════

class ProductCategoryAppArt(models.Model):
    _inherit = 'product.category'

    odoo_id = fields.Integer(string='Odoo ID', compute='_compute_odoo_id', store=False)

    def _compute_odoo_id(self):
        for rec in self:
            rec.odoo_id = rec.id


# ══════════════════════════════════════════════════════════════════════════════
# account.move — extended fields
# ══════════════════════════════════════════════════════════════════════════════

class AccountMoveAppArt(models.Model):
    _inherit = 'account.move'

    x_studio_synchronise = fields.Integer(
        string='Synchronisé',
        default=0,
    )