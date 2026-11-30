from datetime import timedelta, timezone

from dateutil import parser as dtparser
from odoo import api, fields, models


def _lunes(d):
    return d - timedelta(days=d.weekday())


def _a_datetime(valor):
    """Convierte una fecha ISO (como la envía n8n) a datetime UTC sin zona."""
    if not valor:
        return False
    d = dtparser.isoparse(valor) if isinstance(valor, str) else valor
    if d.tzinfo:
        d = d.astimezone(timezone.utc).replace(tzinfo=None)
    return d


class SipdDatasetSemanal(models.Model):
    _name = "sipd.dataset.semanal"
    _description = "SIPD - Dataset semanal por producto"
    _order = "product_id, semana_inicio"

    product_id = fields.Many2one("product.product", "Producto", required=True, index=True, ondelete="cascade")
    sku = fields.Char(related="product_id.default_code", store=True, string="SKU")
    semana_inicio = fields.Date("Semana (lunes)", required=True, index=True)
    unidades_vendidas = fields.Float("Unidades vendidas")
    stock_cierre = fields.Float("Stock al cierre")
    precio_prom = fields.Float("Precio promedio")

    if hasattr(models, "Constraint"):           # Odoo 19
        _producto_semana_unico = models.Constraint(
            "unique(product_id, semana_inicio)", "Ya existe un registro para ese producto y semana.")
    else:                                       # Odoo 17-18
        _sql_constraints = [("producto_semana_unico", "unique(product_id, semana_inicio)",
                             "Ya existe un registro para ese producto y semana.")]

    @api.model
    def cargar(self, filas):
        """Inserta o actualiza filas {sku|product_id, semana_inicio, unidades_vendidas, precio_prom, stock_cierre}.
        Lo llama el flujo WF-01 de n8n."""
        Product = self.env["product.product"].with_context(active_test=False)
        skus = {f.get("sku") for f in filas if f.get("sku") and not f.get("product_id")}
        por_sku = {p.default_code: p.id for p in Product.search([("default_code", "in", list(skus))])} if skus else {}
        normal = []
        for f in filas:
            pid = f.get("product_id") or por_sku.get(f.get("sku"))
            if pid:
                normal.append((int(pid), fields.Date.to_date(f["semana_inicio"]), f))
        pids = list({p for p, _, _ in normal})
        existentes = {(r.product_id.id, r.semana_inicio): r for r in self.search([("product_id", "in", pids)])}
        creados = actualizados = 0
        nuevos = []
        for pid, semana, f in normal:
            vals = {"unidades_vendidas": f.get("unidades_vendidas") or 0.0}
            if f.get("precio_prom") not in (None, ""):
                vals["precio_prom"] = f["precio_prom"]
            if f.get("stock_cierre") not in (None, ""):
                vals["stock_cierre"] = f["stock_cierre"]
            reg = existentes.get((pid, semana))
            if reg:
                reg.write(vals); actualizados += 1
            else:
                nuevos.append(dict(vals, product_id=pid, semana_inicio=semana)); creados += 1
        if nuevos:
            self.create(nuevos)
        return {"creados": creados, "actualizados": actualizados, "omitidos": len(filas) - len(normal)}

    @api.model
    def historial(self, semanas=20, lead_time=6, horizonte=4, minimo=9):
        """Devuelve, por producto, la solicitud lista para POST /predict (flujo WF-02).
        Solo semanas completas (anteriores al lunes actual) y productos con historial suficiente.
        Incluye la categoría y sus ventas semanales para el pronóstico por categoría."""
        hoy = _lunes(fields.Date.context_today(self))
        filas = self.search([("semana_inicio", "<", hoy)], order="product_id, semana_inicio")
        por_producto = {}
        por_categoria = {}          # ventas semanales sumadas por categoría (pronóstico por categoría)
        for r in filas:
            por_producto.setdefault(r.product_id, []).append(r)
            k = (r.product_id.categ_id.id, r.semana_inicio)
            por_categoria[k] = por_categoria.get(k, 0.0) + r.unidades_vendidas
        salida = []
        for producto, regs in por_producto.items():
            regs = regs[-semanas:]
            if len(regs) < minimo or not producto.default_code:
                continue
            salida.append({
                "sku": producto.default_code,
                "horizonte_semanas": horizonte,
                "lead_time_semanas": lead_time,
                "stock_actual": max(0.0, producto.qty_available),
                "historial": [{"semana_inicio": str(r.semana_inicio), "unidades_vendidas": r.unidades_vendidas,
                               "stock_cierre": r.stock_cierre} for r in regs],
                "categoria": producto.categ_id.name or "",
                "historial_categoria": [{"semana_inicio": str(r.semana_inicio),
                                         "unidades_vendidas": por_categoria.get((producto.categ_id.id, r.semana_inicio), 0.0)}
                                        for r in regs],
            })
        return salida


class SipdModelo(models.Model):
    _name = "sipd.modelo"
    _description = "SIPD - Versión de modelo entrenado"
    _order = "fecha desc"

    name = fields.Char("Versión", required=True)
    algoritmo = fields.Char("Algoritmo")
    mae = fields.Float("MAE", digits=(12, 3))
    rmse = fields.Float("RMSE", digits=(12, 3))
    mape = fields.Float("MAPE (%)", digits=(12, 2))
    vigente = fields.Boolean("Vigente")
    fecha = fields.Datetime("Registrado", default=fields.Datetime.now)

    @api.model
    def registrar(self, info):
        """Registra la versión que informa GET /evaluate y la marca como vigente."""
        version = info.get("version") or "sin-version"
        reg = self.search([("name", "=", version)], limit=1)
        vals = {"name": version, "algoritmo": info.get("algoritmo"), "mae": info.get("mae") or 0,
                "rmse": info.get("rmse") or 0, "mape": info.get("mape") or 0, "vigente": True}
        if reg:
            reg.write(vals)
        else:
            reg = self.create(vals)
        (self.search([("vigente", "=", True)]) - reg).write({"vigente": False})
        return reg.id


class SipdPrediccion(models.Model):
    _name = "sipd.prediccion"
    _description = "SIPD - Predicción de demanda"
    _order = "fecha desc, product_id"

    product_id = fields.Many2one("product.product", "Producto", required=True, index=True, ondelete="cascade")
    sku = fields.Char(related="product_id.default_code", store=True, string="SKU")
    categ_id = fields.Many2one(related="product_id.categ_id", store=True, string="Categoría")
    modelo_id = fields.Many2one("sipd.modelo", "Modelo", ondelete="set null")
    fecha = fields.Date("Fecha de predicción", default=fields.Date.context_today)
    semana_objetivo = fields.Date("Primera semana estimada")
    demanda_semanal = fields.Char("Demanda por semana")
    demanda_horizonte = fields.Float("Demanda estimada (horizonte)")
    stock_actual = fields.Float("Stock actual")
    rotacion = fields.Selection([("Alta", "Alta"), ("Media", "Media"), ("Baja", "Baja")], "Rotación")
    cantidad_sugerida = fields.Float("Cantidad sugerida")
    alerta = fields.Char("Alerta")

    @api.model
    def registrar(self, predicciones):
        """Guarda las respuestas de POST /predict y crea las alertas (flujos WF-02 y WF-03)."""
        Product = self.env["product.product"].with_context(active_test=False)
        skus = [p.get("sku") for p in predicciones if p.get("sku")]
        productos = {p.default_code: p for p in Product.search([("default_code", "in", skus)])}
        modelo = self.env["sipd.modelo"].search([("vigente", "=", True)], limit=1)
        hoy = fields.Date.context_today(self)
        proxima = _lunes(hoy) + timedelta(weeks=1)
        alertas = []
        creadas = 0
        for p in predicciones:
            producto = productos.get(p.get("sku"))
            if not producto or "demanda_estimada" not in p:
                continue
            dem = p.get("demanda_estimada") or []
            pred = self.create({
                "product_id": producto.id, "modelo_id": modelo.id or False, "fecha": hoy,
                "semana_objetivo": proxima, "demanda_semanal": ", ".join(str(x) for x in dem),
                "demanda_horizonte": sum(dem), "stock_actual": producto.qty_available,
                "rotacion": p.get("rotacion"), "cantidad_sugerida": p.get("cantidad_sugerida") or 0,
                "alerta": p.get("alerta") or False,
            })
            creadas += 1
            if p.get("alerta"):
                al = self.env["sipd.alerta"].create({"prediccion_id": pred.id, "tipo": p["alerta"]})
                alertas.append({"sku": producto.default_code, "producto": producto.name, "tipo": al.tipo,
                                "severidad": al.severidad, "stock": producto.qty_available,
                                "demanda_horizonte": round(sum(dem), 1),
                                "cantidad_sugerida": p.get("cantidad_sugerida") or 0})
        return {"predicciones": creadas, "alertas": alertas}


class SipdAlerta(models.Model):
    _name = "sipd.alerta"
    _description = "SIPD - Alerta de inventario"
    _order = "create_date desc"

    prediccion_id = fields.Many2one("sipd.prediccion", "Predicción", required=True, ondelete="cascade")
    product_id = fields.Many2one(related="prediccion_id.product_id", store=True, string="Producto")
    sku = fields.Char(related="prediccion_id.sku", store=True, string="SKU")
    tipo = fields.Selection([("QUIEBRE_INMINENTE", "Quiebre inminente"), ("SOBRESTOCK", "Sobrestock"),
                             ("BAJA_ROTACION", "Baja rotación")], "Tipo", required=True)
    severidad = fields.Selection([("alta", "Alta"), ("media", "Media"), ("baja", "Baja")], "Severidad",
                                 compute="_compute_severidad", store=True)
    estado = fields.Selection([("pendiente", "Pendiente"), ("revisada", "Revisada")], "Estado", default="pendiente")
    stock_actual = fields.Float(related="prediccion_id.stock_actual", string="Stock")
    demanda_horizonte = fields.Float(related="prediccion_id.demanda_horizonte", string="Demanda estimada")
    cantidad_sugerida = fields.Float(related="prediccion_id.cantidad_sugerida", string="Cantidad sugerida")

    @api.depends("tipo")
    def _compute_severidad(self):
        for a in self:
            a.severidad = {"QUIEBRE_INMINENTE": "alta", "SOBRESTOCK": "media"}.get(a.tipo, "baja")

    def action_marcar_revisada(self):
        self.write({"estado": "revisada"})


class SipdEjecucion(models.Model):
    _name = "sipd.ejecucion"
    _description = "SIPD - Ejecución de flujos n8n"
    _order = "inicio desc"

    flujo = fields.Char("Flujo", required=True)
    inicio = fields.Datetime("Inicio")
    fin = fields.Datetime("Fin")
    estado = fields.Selection([("ok", "Correcto"), ("error", "Error")], "Estado", required=True)
    registros = fields.Integer("Registros procesados")
    mensaje = fields.Text("Mensaje")

    @api.model
    def registrar(self, flujo, estado, inicio=None, fin=None, registros=0, mensaje=""):
        """Bitácora de cada ejecución (RNF10). Lo llaman WF-01..WF-03 y WF-04."""
        rec = self.create({"flujo": flujo, "estado": estado, "inicio": _a_datetime(inicio) or fields.Datetime.now(),
                           "fin": _a_datetime(fin) or fields.Datetime.now(), "registros": int(registros or 0),
                           "mensaje": mensaje or ""})
        return rec.id
