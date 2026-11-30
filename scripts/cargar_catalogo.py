"""Carga el catálogo limpio (y opcionalmente el stock actual) en Odoo.

Uso:
  python cargar_catalogo.py --db leanova --user tu@correo.com --password CLAVE ^
         --catalogo ../datos/catalogo_limpio.csv [--stock ../datos/stock_actual_PRUEBA.csv]

Se puede ejecutar varias veces: los productos existentes (mismo código) se actualizan.
"""
import argparse
import csv

from odoo_api import Odoo, argumentos


def main():
    p = argumentos(argparse.ArgumentParser(description=__doc__))
    p.add_argument("--catalogo", required=True)
    p.add_argument("--stock", help="CSV sku,cantidad con las existencias actuales")
    a = p.parse_args()
    odoo = Odoo(a.url, a.db, a.user, a.password)
    print(f"Conectado a Odoo {odoo.version}, base {a.db}")

    # categorías: LEANOVA / <categoría>
    raiz = odoo.search_read("product.category", [("name", "=", "LEANOVA"), ("parent_id", "=", False)], ["id"])
    raiz_id = raiz[0]["id"] if raiz else odoo.call("product.category", "create", {"name": "LEANOVA"})
    filas = list(csv.DictReader(open(a.catalogo, encoding="utf-8")))
    cats = {}
    for nombre in sorted({f["categoria"] for f in filas}):
        r = odoo.search_read("product.category", [("name", "=", nombre), ("parent_id", "=", raiz_id)], ["id"])
        cats[nombre] = r[0]["id"] if r else odoo.call("product.category", "create",
                                                       {"name": nombre, "parent_id": raiz_id})

    existentes = {p["default_code"]: p["id"] for p in odoo.search_read(
        "product.template", [("default_code", "!=", False)], ["default_code"], context={"active_test": False})}
    creados = actualizados = 0
    for f in filas:
        vals = {
            "name": f["nombre"], "default_code": f["sku"], "categ_id": cats[f["categoria"]],
            "list_price": float(f["precio_feria"]), "standard_price": float(f["costo"]),
            "sale_ok": True, "purchase_ok": True,
            "description_sale": f"Colores: {f['colores']}" if f["colores"] else False,
        }
        if odoo.version >= 18:
            vals.update(type="consu", is_storable=True)       # Odoo 18-19: "Rastrear inventario"
        else:
            vals.update(detailed_type="product")              # Odoo 17: "Almacenable"
        if f["sku"] in existentes:
            odoo.call("product.template", "write", [existentes[f["sku"]]], vals); actualizados += 1
        else:
            existentes[f["sku"]] = odoo.call("product.template", "create", vals); creados += 1
    print(f"Productos: {creados} creados, {actualizados} actualizados")

    if a.stock:
        ubic = odoo.search_read("stock.warehouse", [], ["lot_stock_id"], limit=1)[0]["lot_stock_id"][0]
        prods = {p["default_code"]: p["id"] for p in odoo.search_read(
            "product.product", [("default_code", "!=", False)], ["default_code"])}
        n = 0
        for f in csv.DictReader(open(a.stock, encoding="utf-8")):
            pid = prods.get(f["sku"])
            if not pid:
                continue
            q = odoo.search_read("stock.quant", [("product_id", "=", pid), ("location_id", "=", ubic)], ["id"])
            qid = q[0]["id"] if q else odoo.call("stock.quant", "create",
                                                 {"product_id": pid, "location_id": ubic}, context={"inventory_mode": True})
            odoo.call("stock.quant", "write", [qid], {"inventory_quantity": float(f["cantidad"])},
                      context={"inventory_mode": True})
            odoo.call("stock.quant", "action_apply_inventory", [qid], context={"inventory_mode": True})
            n += 1
        print(f"Existencias cargadas para {n} productos")
    print("LISTO")


if __name__ == "__main__":
    main()
