from odoo import models


class ImportArticle(models.TransientModel):
    _name = 'import.article'
    _description = 'Import Article'

    def action_import_article(self):
        pass


class ImportCategorie(models.TransientModel):
    _name = 'import.categorie'
    _description = 'Import Categorie'

    def action_import_categorie(self):
        pass


class ImportFacture(models.TransientModel):
    _name = 'import.facture'
    _description = 'Import Facture'

    def action_import_facture(self):
        pass


class ImportPrix(models.TransientModel):
    _name = 'import.prix'
    _description = 'Import Prix'

    def action_import_prix(self):
        pass


class ImportTransfer(models.TransientModel):
    _name = 'import.transfer'
    _description = 'Import Transfer'

    def action_import_transfer(self):
        pass