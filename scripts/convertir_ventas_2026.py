"""Convierte el Excel de ventas 2026 (notas reales + sintéticas) a los archivos que usa el SIPD.

Uso (desde la carpeta sipd):
  .venv/bin/python scripts/convertir_ventas_2026.py "datos/LEANOVA_Ventas_2026.xlsx"

Genera:
  datos/catalogo_ventas_2026.csv            141 productos de las notas, con código V001...
  datos/ventas_2026_notas.csv               todas las notas (reales + sintéticas) para cargar en Odoo
  datos/ventas_2026_notas_REALES.csv        solo las notas reales (respaldo para el informe)
  datos/equivalencias_productos.csv         sugerencia de equivalencia con LEANOVA_INVENTARIO (para revisar)
  ia-service/datos/ventas_2026_semanal.csv          dataset semanal completo (para entrenar)
  ia-service/datos/ventas_2026_REALES_semanal.csv   dataset semanal solo con notas reales

Las preventas no se cargan como ventas. Cada línea conserva su origen (Real / Sintético).
"""
import csv
import difflib
import os
import re
import sys
import unicodedata
from collections import defaultdict
from datetime import timedelta

import openpyxl

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COSTO_SOBRE_PRECIO = 0.70   # supuesto: no hay facturas de compra por producto


def norm(s):
    s = unicodedata.normalize("NFKD", str(s).lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9 ]", " ", s)


def lunes(d):
    return (d - timedelta(days=d.weekday())).date()


def main():
    origen = sys.argv[1] if len(sys.argv) > 1 else os.path.join(BASE, "datos", "LEANOVA_Ventas_2026.xlsx")
    wb = openpyxl.load_workbook(origen, data_only=True)
    filas = [r for r in wb["Ventas"].iter_rows(min_row=2, values_only=True) if r[0]]
    ventas = [r for r in filas if r[4] == "Venta"]
    preventas = len({r[0] for r in filas if r[4] != "Venta"})

    # catálogo de las notas: código por orden de ventas (Bs) dentro de la hoja Productos
    prods = [r for r in wb["Productos"].iter_rows(min_row=2, values_only=True) if r[0]]
    sku = {p[0]: f"V{i:03d}" for i, p in enumerate(prods, 1)}
    precio = defaultdict(list)
    for r in ventas:
        precio[r[8]].append((r[9], r[10]))
    with open(os.path.join(BASE, "datos", "catalogo_ventas_2026.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["sku", "nombre", "categoria", "precio_caja", "precio_docena", "precio_feria", "costo",
                    "unidades_caja", "colores", "datos_completados"])
        for p in prods:
            u = sum(q for q, _ in precio[p[0]]) or 1
            prom = round(sum(q * pr for q, pr in precio[p[0]]) / u, 2)
            w.writerow([sku[p[0]], p[0].upper(), p[1], "", "", prom, round(prom * COSTO_SOBRE_PRECIO, 2), "", "",
                        "precio = promedio de las notas; costo estimado (70 %)"])

    # notas para Odoo
    cab = ["fecha", "nro_nota", "sku", "producto", "cantidad", "precio_unitario", "cliente", "origen"]
    def escribir(nombre, filas_):
        with open(os.path.join(BASE, "datos", nombre), "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f); w.writerow(cab)
            for r in filas_:
                cliente = r[5] if r[5] and r[5] != "Sin nombre" else "CLIENTE SIN NOMBRE"
                nro = ("NV-" + str(r[0])) if r[3] == "Real" else ("NV-SINT-" + str(r[0]).replace("S-", ""))
                w.writerow([r[1].strftime("%Y-%m-%d"), nro, sku[r[8]], r[8], r[9], r[10], cliente, r[3]])
    escribir("ventas_2026_notas.csv", ventas)
    escribir("ventas_2026_notas_REALES.csv", [r for r in ventas if r[3] == "Real"])

    # dataset semanal completo (todas las semanas x todos los productos, 0 si no hubo venta)
    semanas = sorted({lunes(r[1]) for r in ventas})
    s, fin = semanas[0], semanas[-1]
    ultimo_dia = max(r[1] for r in ventas).date()
    semanas = []
    while s <= fin:
        if s + timedelta(days=6) <= ultimo_dia:      # solo semanas completas (lunes a domingo)
            semanas.append(s)
        s += timedelta(days=7)
    descartadas = [r for r in ventas if lunes(r[1]) > semanas[-1]]
    def dataset(nombre, filas_):
        und, monto, org = defaultdict(float), defaultdict(float), defaultdict(set)
        for r in filas_:
            k = (sku[r[8]], lunes(r[1])); und[k] += r[9]; monto[k] += r[11]; org[k].add(r[3])
        with open(os.path.join(BASE, "ia-service", "datos", nombre), "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["sku", "semana_inicio", "unidades_vendidas", "stock_cierre", "precio_prom", "origen"])
            for p in prods:
                for sem in semanas:  # la última semana incompleta no entra al dataset (sí a Odoo)
                    k = (sku[p[0]], sem); u = und.get(k, 0)
                    o = "/".join(sorted(org[k])) if k in org else "Sin venta"
                    w.writerow([k[0], sem.isoformat(), int(u), "", round(monto[k] / u, 2) if u else "", o])
        return len(prods) * len(semanas)
    n_all = dataset("ventas_2026_semanal.csv", ventas)
    dataset("ventas_2026_REALES_semanal.csv", [r for r in ventas if r[3] == "Real"])

    # equivalencias sugeridas con el inventario (para revisar a mano)
    inv = list(csv.DictReader(open(os.path.join(BASE, "datos", "catalogo_limpio.csv"), encoding="utf-8")))
    nombres = {norm(c["nombre"]): c for c in inv}
    with open(os.path.join(BASE, "datos", "equivalencias_productos.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["sku_ventas", "producto_ventas", "sku_inventario_sugerido", "producto_inventario_sugerido",
                    "similitud", "confirmar (SI/NO)"])
        for p in prods:
            m = difflib.get_close_matches(norm(p[0]), list(nombres), n=1, cutoff=0.6)
            sc = difflib.SequenceMatcher(None, norm(p[0]), m[0]).ratio() if m else 0
            c = nombres[m[0]] if m else {"sku": "", "nombre": ""}
            w.writerow([sku[p[0]], p[0], c["sku"], c["nombre"], round(sc, 2), ""])

    reales = len({r[0] for r in ventas if r[3] == "Real"})
    print(f"Productos: {len(prods)} | semanas: {len(semanas)} ({semanas[0]} a {semanas[-1]}) | filas dataset: {n_all}")
    print(f"Semana incompleta excluida del dataset: {len({r[0] for r in descartadas})} notas del {descartadas[0][1]:%d/%m/%Y} (sí se cargan en Odoo)" if descartadas else "")
    print(f"Notas de venta: {len({r[0] for r in ventas})} ({reales} reales) | preventas no cargadas: {preventas}")


if __name__ == "__main__":
    main()
