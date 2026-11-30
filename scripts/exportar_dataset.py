"""Exporta la tabla sipd.dataset.semanal de Odoo a CSV para entrenar el modelo (incluye la categoría).

  python exportar_dataset.py --db leanova_real --user tu@correo.com --password CLAVE --salida ../ia-service/datos/dataset.csv
"""
import argparse
import csv
import os

from odoo_api import Odoo, argumentos


def main():
    p = argumentos(argparse.ArgumentParser(description=__doc__))
    p.add_argument("--salida", default="../ia-service/datos/dataset.csv")
    a = p.parse_args()
    odoo = Odoo(a.url, a.db, a.user, a.password)
    filas = odoo.search_read("sipd.dataset.semanal", [], ["sku", "product_id", "semana_inicio", "unidades_vendidas",
                                                         "stock_cierre", "precio_prom"], order="sku, semana_inicio")
    # Categoría de cada producto: el servicio de IA la usa para el pronóstico por categoría
    ids = sorted({r["product_id"][0] for r in filas if r.get("product_id")})
    categoria = {}
    for prod in odoo.search_read("product.product", [("id", "in", ids)], ["categ_id"]):
        categoria[prod["id"]] = (prod["categ_id"][1].split(" / ")[-1] if prod.get("categ_id") else "")
    campos = ["sku", "semana_inicio", "unidades_vendidas", "stock_cierre", "precio_prom", "categoria"]
    os.makedirs(os.path.dirname(a.salida) or ".", exist_ok=True)
    with open(a.salida, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=campos)
        w.writeheader()
        for r in filas:
            fila = {k: r[k] for k in campos[:-1]}
            fila["categoria"] = categoria.get(r["product_id"][0], "") if r.get("product_id") else ""
            w.writerow(fila)
    print(f"{len(filas)} filas exportadas a {a.salida}")


if __name__ == "__main__":
    main()
