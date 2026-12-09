{
    "name": "SIPD - Predicción de demanda e inventario",
    "summary": "Dataset semanal, predicciones, alertas y bitácora de los flujos de n8n",
    "author": "Proyecto de grado SIPD - LEANOVA Import",
    "version": "19.0.1.2.0",
    "category": "Inventory",
    "license": "LGPL-3",
    "depends": ["sale_management", "stock"],
    "data": [
        "security/sipd_security.xml",
        "security/ir.model.access.csv",
        "security/sipd_roles.xml",
        "views/sipd_views.xml",
        "views/sipd_menus.xml",
    ],
    "application": True,
    "installable": True,
}
