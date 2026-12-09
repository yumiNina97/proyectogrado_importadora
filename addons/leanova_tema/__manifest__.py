{
    "name": "LEANOVA Import - Identidad visual",
    "summary": "Logo y colores de LEANOVA Import en Odoo (interfaz y documentos)",
    "author": "Yuvinca Mayumi Nina Urquiola",
    "version": "19.0.1.0.0",
    "category": "Hidden",
    "license": "LGPL-3",
    "depends": ["web"],
    "data": ["data/company.xml"],
    "assets": {
        "web._assets_primary_variables": [
            ("prepend", "leanova_tema/static/src/scss/primary_variables.scss"),
        ],
    },
    "installable": True,
    "application": False,
}
