"""Prueba RNF01: mide en segundos el tiempo de respuesta de POST /predict.

  python medir_predict.py --archivo ../datos/ventas_PRUEBA_semanal.csv --sku E00001 --veces 30

Requiere que el servicio de IA esté publicado en http://localhost:8000 (ver docker-compose).
Guarda cada medición en tiempos_predict.csv para adjuntarlo como evidencia.
"""
import argparse
import csv
import json
import statistics
import time
import urllib.request


def post(url, datos):
    req = urllib.request.Request(url, json.dumps(datos).encode(), {"Content-Type": "application/json"})
    t = time.perf_counter()
    with urllib.request.urlopen(req, timeout=60) as r:
        cuerpo = json.loads(r.read())
    return time.perf_counter() - t, cuerpo


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--url", default="http://localhost:8000")
    p.add_argument("--archivo", required=True, help="CSV semanal (sku,semana_inicio,unidades_vendidas,stock_cierre)")
    p.add_argument("--sku", required=True)
    p.add_argument("--veces", type=int, default=30)
    a = p.parse_args()
    todas = list(csv.DictReader(open(a.archivo, encoding="utf-8")))
    filas = [r for r in todas if r["sku"] == a.sku][-20:]
    if len(filas) < 9:
        raise SystemExit("El producto necesita al menos 9 semanas de historial.")
    datos = {"sku": a.sku, "horizonte_semanas": 4, "lead_time_semanas": 6,
             "stock_actual": float(filas[-1]["stock_cierre"] or 0),
             "historial": [{"semana_inicio": r["semana_inicio"], "unidades_vendidas": float(r["unidades_vendidas"]),
                            "stock_cierre": float(r["stock_cierre"] or 0)} for r in filas]}
    if filas[-1].get("categoria"):          # como lo envía Odoo: ventas de la categoría en las mismas semanas
        cat = filas[-1]["categoria"]
        suma = {}
        for r in todas:
            if r.get("categoria") == cat:
                suma[r["semana_inicio"]] = suma.get(r["semana_inicio"], 0.0) + float(r["unidades_vendidas"])
        datos["categoria"] = cat
        datos["historial_categoria"] = [{"semana_inicio": r["semana_inicio"],
                                         "unidades_vendidas": suma.get(r["semana_inicio"], 0.0)} for r in filas]
    print(json.loads(urllib.request.urlopen(a.url + "/health").read()))
    tiempos = []
    for i in range(1, a.veces + 1):
        t, cuerpo = post(a.url + "/predict", datos)
        tiempos.append(t)
        print(f"{i:3d}  {t:.3f} s")
    print("Última respuesta:", cuerpo)
    with open("tiempos_predict.csv", "w", newline="") as f:
        w = csv.writer(f); w.writerow(["n", "segundos"])
        w.writerows([(i + 1, round(t, 4)) for i, t in enumerate(tiempos)])
    print(f"\nPromedio: {statistics.mean(tiempos):.3f} s | Máximo: {max(tiempos):.3f} s | "
          f"Mínimo: {min(tiempos):.3f} s | Criterio RNF01 (< 5 s): "
          f"{'CUMPLE' if max(tiempos) < 5 else 'NO CUMPLE'}")


if __name__ == "__main__":
    main()
