{
    "name": "Valor del inventario",
    "version": "18.0.1.0.0",
    "category": "Inventory/Inventory",
    "summary": "Reporte de artículos con disponibilidad, costo y valor de venta.",
    "author": "andyengit",
    "maintainer": "andyengit",
    "license": "LGPL-3",
    "depends": ["stock", "account"],
    "external_dependencies": {
        "python": ["xlsxwriter"],
    },
    "data": [
        "security/ir.model.access.csv",
        "wizard/inventory_value_report_views.xml",
        "report/inventory_value_report_reports.xml",
        "report/inventory_value_report_templates.xml",
        "views/inventory_value_report_menus.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "pr_inventory_value_report/static/src/scss/inventory_value_report.scss",
            "pr_inventory_value_report/static/src/xml/inventory_value_report.xml",
            "pr_inventory_value_report/static/src/js/inventory_value_report.js",
        ],
    },
    "installable": True,
    "application": False,
}
