# Separación de funciones por rol (RF15, HU11).
# El personal de ventas registra y confirma ventas; solo el personal de
# almacén valida las entregas y recepciones que mueven el stock.
from odoo import _, models
from odoo.exceptions import AccessError


class StockPicking(models.Model):
    _inherit = "stock.picking"

    def button_validate(self):
        if not self.env.su and not self.env.user.has_group("stock.group_stock_user"):
            raise AccessError(_(
                "Solo el personal de almacén puede validar entregas y recepciones. "
                "Pida al encargado de almacén que confirme la salida del producto."
            ))
        return super().button_validate()
