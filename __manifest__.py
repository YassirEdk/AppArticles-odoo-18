{
    'name': "App Article",
    'description': "App Article",
    'summary': "",
    'author': 'MedAfrica',
    'category': 'base',
    'version': '1.0',
    'description': """
        AppArt is a custom Odoo module designed to manage articles, categories, transfers, prices, and invoices. It provides a structured way to handle product information, pricing details, 
        and transfer records within the Odoo environment.
    """,
    'author': 'Med Africa',
    'website': '',
    'category': '',
    
    'depends': [
        'base','product','stock','purchase','account','sale','queue_job',
        ],

    'data': [
        'security/ir.model.access.csv',
        'views/product_views.xml',
        'views/import_actions_views.xml',
        'views/app_articles_views.xml',
        'views/app_facture_views.xml',
        'views/app_categorie_views.xml',
        'views/app_transfer_views.xml',
        'views/app_prix_views.xml',
        'views/app_articles_menus.xml',
    ],
    'installable': True,
    'application': True,
    'auto_install': False,
}