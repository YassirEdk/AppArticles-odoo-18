{
    'name': "App Article",
    'description': "App Article",
    'summary': "",
    'author': 'MedAfrica',
    'category': 'base',
    'version': '1.0',
    'description': """
        AppArt for outletna
    """,
    'author': 'Med Africa',
    'website': '',
    'category': '',
    'depends': ['base','queue_job',],
    'data': [
        'security/ir.model.access.csv',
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
