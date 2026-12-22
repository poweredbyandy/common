from odoo import api, models


class ReportInventoryValue(models.AbstractModel):
    _name = "report.pr_inventory_value_report.report_inventory_value"
    _description = "Reporte PDF de valor del inventario"

    @api.model
    def _get_report_values(self, docids, data=None):
        wizards = self.env["pr.inventory.value.report"].browse(docids)
        return {
            "doc_ids": wizards.ids,
            "doc_model": "pr.inventory.value.report",
            "docs": wizards,
            "payloads": {wizard.id: wizard._get_payload() for wizard in wizards},
        }
