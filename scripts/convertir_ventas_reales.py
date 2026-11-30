"""Une las dos fuentes de ventas REALES de LEANOVA en un solo catálogo y un solo historial.

Uso (desde la carpeta sipd):
  .venv/bin/python scripts/convertir_ventas_reales.py

Lee:
  datos/LEANOVA_ventas_por_unidad.xlsx       cuaderno de pedidos minoristas (12/08 al 23/11/2026)
  datos/ventas_2026_notas_REALES.csv         notas de venta mayoristas reales (sin preventas)
  datos/catalogo_ventas_2026.csv             productos de las notas (V001 a V141)
  datos/equivalencias_notas_cuaderno.csv     qué código V corresponde a qué código del cuaderno (editable)

Genera:
  datos/catalogo_unificado.csv               catálogo común: códigos del cuaderno + códigos V sin equivalente
  datos/ventas_reales_unificadas.csv         todas las ventas reales, listas para cargar en Odoo
  ia-service/datos/ventas_reales_semanal.csv dataset semanal con la columna categoria (para entrenar)

Los clientes se guardan con un código (CLI-xxx, MAY-xx), no con su nombre.
Las ventas anotadas "por caja" en el cuaderno se pasan a unidades con el precio mayorista
promedio de las notas cuando el producto existe en ellas; si no, se deja el número de cajas.
"""
import csv
import os
import statistics
from collections import defaultdict
from datetime import date, datetime, timedelta

import openpyxl

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
D = lambda *p: os.path.join(BASE, *p)
COSTO_SOBRE_PRECIO = 0.70
INICIO = date(2026, 8, 10)        # primera semana completa que comparten las dos fuentes
# categorías de las notas -> categorías del cuaderno
CATEGORIAS = {"Cocina": "Cocina", "Baño": "Baño", "Organización": "Hogar y decoración",
              "Muebles y mesas": "Hogar y decoración", "Otros": "Hogar y decoración",
              "Roperos y zapateros": "Zapateros", "Termos y tomatodos": "Termos y tomatodos",
              "Electrodomésticos": "Electrodomésticos", "Lavandería": "Lavandería y limpieza",
              "Limpieza": "Lavandería y limpieza"}


def lunes(d):
    return d - timedelta(days=d.weekday())


def leer_csv(nombre):
    return list(csv.DictReader(open(D("datos", nombre), encoding="utf-8")))


def main():
    wb = openpyxl.load_workbook(D("datos", "LEANOVA_ventas_por_unidad.xlsx"), data_only=True)
    def hoja(n):
        filas = list(wb[n].iter_rows(values_only=True))
        return [dict(zip(filas[0], f)) for f in filas[1:] if f[0]]
    cuaderno = [r for r in hoja("Ventas") if r["Cuenta como venta"] == "Sí"]
    productos_c = {r["Código"]: r for r in hoja("Productos")}
    notas = leer_csv("ventas_2026_notas_REALES.csv")
    cat_notas = {r["sku"]: r for r in leer_csv("catalogo_ventas_2026.csv")}
    equiv = {r["sku_notas"]: r["codigo_cuaderno"].strip() for r in leer_csv("equivalencias_notas_cuaderno.csv")
             if r["codigo_cuaderno"].strip()}

    # ---------- catálogo unificado ----------
    precios_may = defaultdict(list)
    for r in notas:
        precios_may[equiv.get(r["sku"], r["sku"])].append(float(r["precio_unitario"]))
    catalogo = {}
    for cod, p in productos_c.items():
        precio = p["Precio mediano (Bs)"] or (statistics.median(precios_may[cod]) if precios_may[cod] else 0)
        catalogo[cod] = {"sku": cod, "nombre": str(p["Producto"]).upper(), "categoria": p["Categoría"],
                         "precio_docena": round(statistics.mean(precios_may[cod]), 2) if precios_may[cod] else "",
                         "precio_feria": round(float(precio), 2), "origen": "Cuaderno" + (" y notas" if precios_may[cod] else "")}
    for sku, p in cat_notas.items():
        if sku in equiv or sku in catalogo:
            continue
        cat = "Roperos" if "ROPERO" in p["nombre"] else CATEGORIAS.get(p["categoria"], "Hogar y decoración")
        catalogo[sku] = {"sku": sku, "nombre": p["nombre"], "categoria": cat,
                         "precio_docena": p["precio_feria"], "precio_feria": float(p["precio_feria"]), "origen": "Notas"}
    with open(D("datos", "catalogo_unificado.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["sku", "nombre", "categoria", "precio_caja", "precio_docena", "precio_feria", "costo",
                    "unidades_caja", "colores", "datos_completados"])
        for c in sorted(catalogo.values(), key=lambda c: c["sku"]):
            w.writerow([c["sku"], c["nombre"], c["categoria"], "", c["precio_docena"], c["precio_feria"],
                        round(c["precio_feria"] * COSTO_SOBRE_PRECIO, 2), "", "",
                        f"fuente: {c['origen']}; precio_feria = mediana minorista o promedio de notas; costo estimado (70 %)"])

    # ---------- ventas unificadas (para Odoo) ----------
    clientes_may = {}
    def cliente_may(nombre):
        if nombre == "CLIENTE SIN NOMBRE":
            return nombre
        return clientes_may.setdefault(nombre, f"MAY-{len(clientes_may) + 1:02d}")
    ventas, cajas = [], []
    for r in notas:
        sku = equiv.get(r["sku"], r["sku"])
        ventas.append({"fecha": r["fecha"], "nro_nota": r["nro_nota"], "sku": sku,
                       "producto": catalogo[sku]["nombre"].capitalize(), "cantidad": float(r["cantidad"]),
                       "precio_unitario": float(r["precio_unitario"]), "cliente": cliente_may(r["cliente"]),
                       "origen": "Mayorista (nota)"})
    for r in cuaderno:
        fecha = r["Fecha"].date() if isinstance(r["Fecha"], datetime) else r["Fecha"]
        cant = float(r["Cantidad"])
        total = r["Total línea (Bs)"]
        precio = float(r["Precio unitario (Bs)"] or 0)
        cod = r["Código producto"]
        if r["Tipo de venta"] == "Mayorista (caja)" and total and precios_may[cod]:
            unidades = max(1, round(float(total) / statistics.mean(precios_may[cod])))
            cajas.append(f"{r['ID pedido']} {cod}: {cant:g} caja(s) -> {unidades} u")
            cant, precio = float(unidades), round(float(total) / unidades, 2)
        ventas.append({"fecha": fecha.isoformat(), "nro_nota": r["ID pedido"], "sku": cod,
                       "producto": r["Producto"], "cantidad": cant, "precio_unitario": precio,
                       "cliente": r["ID cliente"], "origen": "Minorista (cuaderno)"})
    ventas.sort(key=lambda v: (v["fecha"], v["nro_nota"]))
    with open(D("datos", "ventas_reales_unificadas.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(ventas[0]))
        w.writeheader(); w.writerows(ventas)

    # ---------- dataset semanal (para entrenar) ----------
    ultimo = max(date.fromisoformat(v["fecha"]) for v in ventas if v["origen"].startswith("Minorista"))
    fin = lunes(ultimo) - timedelta(days=7) if ultimo.weekday() < 6 else lunes(ultimo)   # última semana completa
    semanas, s = [], INICIO
    while s <= fin:
        semanas.append(s); s += timedelta(days=7)
    und, monto, org = defaultdict(float), defaultdict(float), defaultdict(set)
    for v in ventas:
        sem = lunes(date.fromisoformat(v["fecha"]))
        if INICIO <= sem <= fin:
            k = (v["sku"], sem)
            und[k] += v["cantidad"]; monto[k] += v["cantidad"] * v["precio_unitario"]; org[k].add(v["origen"].split()[0])
    con_venta = sorted({k[0] for k in und})
    with open(D("ia-service", "datos", "ventas_reales_semanal.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["sku", "semana_inicio", "unidades_vendidas", "stock_cierre", "precio_prom", "categoria", "origen"])
        for sku in con_venta:
            for sem in semanas:
                k = (sku, sem); u = und.get(k, 0)
                w.writerow([sku, sem.isoformat(), round(u, 2), "", round(monto[k] / u, 2) if u else "",
                            catalogo[sku]["categoria"], "/".join(sorted(org[k])) if k in org else "Sin venta"])

    filas = len(con_venta) * len(semanas)
    ceros = filas - len(und)
    print(f"Catálogo unificado: {len(catalogo)} productos "
          f"({sum(1 for c in catalogo.values() if c['origen'] != 'Notas')} del cuaderno, "
          f"{sum(1 for c in catalogo.values() if c['origen'] == 'Notas')} solo de las notas)")
    print(f"Ventas reales: {len({v['nro_nota'] for v in ventas})} notas/pedidos, {len(ventas)} líneas, "
          f"{sum(v['cantidad'] for v in ventas):,.0f} unidades")
    print(f"Dataset semanal: {len(con_venta)} productos x {len(semanas)} semanas "
          f"({semanas[0]} a {semanas[-1]}) = {filas} filas; {100 * ceros / filas:.1f} % sin ventas")
    if cajas:
        print("Ventas por caja pasadas a unidades:", "; ".join(cajas))


if __name__ == "__main__":
    main()
