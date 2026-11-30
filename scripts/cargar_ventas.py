"""Carga ventas históricas (notas de venta) en Odoo como pedidos de venta confirmados.

Sirve igual para los datos de prueba y para las ventas reales transcritas en la plantilla:
  python cargar_ventas.py --db leanova --user tu@correo.com --password CLAVE --archivo ../datos/ventas_PRUEBA_notas.csv
  python cargar_ventas.py --db leanova --user tu@correo.com --password CLAVE --archivo ../datos/plantilla_ventas_reales.xlsx

Cada nota (nro_nota) se convierte en un pedido con la fecha original. Como esas ventas ya se
entregaron en el pasado, se cancela la entrega que Odoo genera: el stock actual se carga aparte
con cargar_catalogo.py --stock (o con un inventario físico real).
Se puede interrumpir y volver a ejecutar: las notas ya cargadas se saltan.
"""
import argparse
import csv
from collections import OrderedDict
from datetime import date, datetime

from odoo_api import Odoo, argumentos


def leer(archivo):
    if archivo.lower().endswith(".xlsx"):
        import openpyxl
        ws = openpyxl.load_workbook(archivo, data_only=True)["Ventas"]
        cab = [c.value for c in ws[1]]
        filas = [dict(zip(cab, r)) for r in ws.iter_rows(min_row=2, values_only=True) if any(r)]
    else:
        filas = list(csv.DictReader(open(archivo, encoding="utf-8")))
    for f in filas:
        if isinstance(f["fecha"], (datetime, date)):
            f["fecha"] = f["fecha"].strftime("%Y-%m-%d")
        f["fecha"] = str(f["fecha"])[:10]
        f["nro_nota"] = str(f["nro_nota"]).strip()
        f["sku"] = str(f["sku"]).strip()
        f["cantidad"] = float(f["cantidad"])
        f["precio_unitario"] = float(f["precio_unitario"])
        f["cliente"] = (f.get("cliente") or "CONSUMIDOR FINAL").strip()
    return filas


def main():
    p = argumentos(argparse.ArgumentParser(description=__doc__))
    p.add_argument("--archivo", required=True, help="CSV o XLSX con columnas fecha,nro_nota,sku,cantidad,precio_unitario,cliente")
    p.add_argument("--limite", type=int, default=0, help="cargar solo las primeras N notas (para probar)")
    a = p.parse_args()
    odoo = Odoo(a.url, a.db, a.user, a.password)
    filas = leer(a.archivo)
    notas = OrderedDict()
    for f in sorted(filas, key=lambda r: (r["fecha"], r["nro_nota"])):
        notas.setdefault(f["nro_nota"], []).append(f)
    prods = {p["default_code"]: p["id"] for p in odoo.search_read(
        "product.product", [("default_code", "!=", False)], ["default_code"], context={"active_test": False})}
    faltan = sorted({f["sku"] for f in filas if f["sku"] not in prods})
    if faltan:
        print(f"AVISO: {len(faltan)} códigos no existen en Odoo y se omiten: {', '.join(faltan[:15])}")
    ya = {o["client_order_ref"] for o in odoo.search_read("sale.order", [("client_order_ref", "!=", False)],
                                                         ["client_order_ref"])}
    clientes = {}
    pendientes = [(k, v) for k, v in notas.items() if k not in ya]
    if a.limite:
        pendientes = pendientes[:a.limite]
    print(f"Notas en el archivo: {len(notas)} | ya cargadas: {len(notas) - len([k for k in notas if k not in ya])} "
          f"| por cargar ahora: {len(pendientes)}")
    lote = []
    for i, (nro, lineas) in enumerate(pendientes, 1):
        nombre = lineas[0]["cliente"]
        if nombre not in clientes:
            r = odoo.search_read("res.partner", [("name", "=", nombre)], ["id"], limit=1)
            clientes[nombre] = r[0]["id"] if r else odoo.call("res.partner", "create", {"name": nombre})
        ol = [(0, 0, {"product_id": prods[l["sku"]], "product_uom_qty": l["cantidad"],
                      "price_unit": l["precio_unitario"]}) for l in lineas if l["sku"] in prods]
        if not ol:
            continue
        fecha = lineas[0]["fecha"] + " 12:00:00"
        oid = odoo.call("sale.order", "create", {"partner_id": clientes[nombre], "client_order_ref": nro,
                                                 "date_order": fecha, "order_line": ol})
        lote.append((oid, fecha))
        if len(lote) == 50 or i == len(pendientes):
            ids = [o for o, _ in lote]
            odoo.call("sale.order", "action_confirm", ids)
            for oid_, f_ in lote:                      # al confirmar, Odoo pone la fecha de hoy: se restaura
                odoo.call("sale.order", "write", [oid_], {"date_order": f_})
            entregas = odoo.search_read("stock.picking", [("sale_id", "in", ids),
                                                          ("state", "not in", ["done", "cancel"])], ["id"])
            if entregas:
                odoo.call("stock.picking", "action_cancel", [e["id"] for e in entregas])
            lote = []
            print(f"  {i}/{len(pendientes)} notas cargadas")
    print("LISTO")


if __name__ == "__main__":
    main()
