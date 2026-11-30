"""
SIPD - Generador de DATOS DE PRUEBA (no son ventas reales).

Uso:
    python generar_datos_prueba.py ../datos/LEANOVA_INVENTARIO.xlsx ../datos

Lee el catálogo real de la empresa (hoja Inventario_General), lo limpia y
simula 104 semanas de ventas para poder montar y probar todo el sistema
(Odoo, n8n y el servicio de IA) mientras se transcriben las ventas reales.

Todo lo generado queda marcado:
  - los archivos llevan PRUEBA en el nombre,
  - la columna "origen" vale "PRUEBA",
  - el cliente se llama "CLIENTE DE PRUEBA".
Con la misma semilla (SEMILLA) se obtienen exactamente los mismos datos.

Salidas:
  catalogo_limpio.csv           catálogo listo para Odoo (dato real + completados marcados)
  ventas_PRUEBA_notas.csv       ventas a nivel de nota (mismo formato que la plantilla real)
  ventas_PRUEBA_semanal.csv     dataset semanal por producto (entrada del modelo)
  stock_actual_PRUEBA.csv       existencias al cierre de la última semana simulada
  plantilla_ventas_reales.xlsx  plantilla para transcribir las notas de venta reales
"""
import csv
import math
import random
import sys
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
from statistics import median

import openpyxl

SEMILLA = 2026
SEMANAS = 104
ULTIMO_LUNES = date(2026, 11, 2)          # última semana completa simulada
PRIMER_LUNES = ULTIMO_LUNES - timedelta(weeks=SEMANAS - 1)
LEAD_TIME_SEM = 6                         # importación: ~6 semanas (igual que el informe)
FACTOR_FERIA = 1.28                       # precio de feria = precio docena x 1,28
FACTOR_COSTO = 0.70                       # costo = 70 % del precio por caja

CATEGORIAS = {
    'Escolar(infantil)': 'Escolar',
    'Termos y Tuppers': 'Termos y Tuppers',
    'Productos de cocina': 'Cocina',
    'Productos para el Hogar': 'Hogar',
}


def limpiar_texto(s):
    return ' '.join(str(s).split()).strip() if s else ''


def leer_catalogo(xlsx):
    wb = openpyxl.load_workbook(xlsx, data_only=True)
    ws = wb['Inventario_General']
    filas = [r for r in ws.iter_rows(min_row=2, values_only=True) if r[0]]
    prods = []
    for r in filas:
        prods.append(dict(
            sku=limpiar_texto(r[0]), nombre=limpiar_texto(r[1]).upper(),
            categoria=CATEGORIAS.get(limpiar_texto(r[2]), limpiar_texto(r[2])),
            precio_caja=r[5] if isinstance(r[5], (int, float)) else None,
            precio_docena=r[6] if isinstance(r[6], (int, float)) else None,
            unidades_caja=int(r[8]) if isinstance(r[8], (int, float)) and r[8] > 0 else None,
            colores=limpiar_texto(r[11]), completado=[]))
    return prods


def completar(prods, rnd):
    """Completa los datos faltantes con reglas explícitas y deja registro."""
    por_cat = defaultdict(list)
    for p in prods:
        if p['precio_caja']:
            por_cat[p['categoria']].append(p['precio_caja'])
    for p in prods:
        if p['precio_caja'] is None and p['precio_docena']:
            p['precio_caja'] = round(p['precio_docena'] / 1.04, 1)
            p['completado'].append('precio_caja')
        if p['precio_docena'] is None and p['precio_caja']:
            p['precio_docena'] = round(p['precio_caja'] * 1.04, 1)
            p['completado'].append('precio_docena')
        if p['precio_caja'] is None:
            m = median(por_cat[p['categoria']])
            p['precio_caja'] = round(m * rnd.uniform(0.8, 1.2), 0)
            p['precio_docena'] = round(p['precio_caja'] * 1.04, 1)
            p['completado'] += ['precio_caja', 'precio_docena']
        if p['unidades_caja'] is None:
            pc = p['precio_caja']
            p['unidades_caja'] = 48 if pc < 20 else 24 if pc < 60 else 12 if pc < 120 else 6
            p['completado'].append('unidades_caja')
        p['precio_feria'] = math.ceil(p['precio_docena'] * FACTOR_FERIA)
        p['costo'] = round(p['precio_caja'] * FACTOR_COSTO, 2)
    return prods


def estacionalidad(cat, lunes):
    """Factor multiplicativo por época del año (supuestos documentados)."""
    m, d = lunes.month, lunes.day
    f = 1.0
    if cat == 'Escolar' and ((m == 1 and d >= 13) or m == 2):
        f *= 2.6                     # inicio de la gestión escolar en Bolivia
    if cat == 'Termos y Tuppers' and ((m == 1 and d >= 20) or (m == 2 and d <= 20)):
        f *= 1.5                     # loncheras y termos para el colegio
    if m == 12 and d <= 24:
        f *= 1.7                     # temporada navideña
    if m == 9 and d >= 15:
        f *= 1.6                     # ferias de septiembre
    if m in (6, 7) and cat in ('Termos y Tuppers', 'Cocina'):
        f *= 1.15                    # invierno: bebidas calientes
    return f


def simular(prods, rnd):
    semanas = [PRIMER_LUNES + timedelta(weeks=i) for i in range(SEMANAS)]
    semanal = []
    for p in prods:
        base = rnd.lognormvariate(1.3, 0.9)              # pocos productos venden mucho (curva ABC)
        tendencia = rnd.uniform(-0.15, 0.30)             # cambio anual
        lanzamiento = 0 if rnd.random() > 0.12 else rnd.randint(10, 60)  # algunos productos se incorporan después
        demanda_media = base
        stock = round(base * 10)
        pedidos = []                                      # (semana_llegada, cantidad)
        for i, lunes in enumerate(semanas):
            for (sl, q) in [x for x in pedidos if x[0] == i]:
                stock += q
            pedidos = [x for x in pedidos if x[0] != i]
            if i < lanzamiento:
                semanal.append((p, lunes, 0, 0)); continue
            mu = base * (1 + tendencia * i / 52) * estacionalidad(p['categoria'], lunes)
            k = 2.0                                       # dispersión (binomial negativa vía gamma-poisson)
            lam = rnd.gammavariate(k, mu / k) if mu > 0 else 0
            demanda = poisson(lam, rnd)
            vendido = min(demanda, stock)
            stock -= vendido
            # política de reposición: punto de reorden con lead time de importación
            ss = 1.65 * (mu * 0.8) * math.sqrt(LEAD_TIME_SEM)
            rop = mu * LEAD_TIME_SEM + ss
            en_camino = sum(q for _, q in pedidos)
            if stock + en_camino <= rop and rnd.random() < 0.85:
                cajas = max(1, math.ceil((mu * 16) / p['unidades_caja']))
                pedidos.append((i + rnd.randint(LEAD_TIME_SEM - 1, LEAD_TIME_SEM + 1), cajas * p['unidades_caja']))
            semanal.append((p, lunes, vendido, stock))
    return semanal


def poisson(lam, rnd):
    if lam <= 0:
        return 0
    if lam > 60:
        return max(0, int(round(rnd.gauss(lam, math.sqrt(lam)))))
    L, k, prod = math.exp(-lam), 0, 1.0
    while True:
        prod *= rnd.random()
        if prod <= L:
            return k
        k += 1


def precio_unitario(p, cantidad):
    if cantidad >= p['unidades_caja']:
        return p['precio_caja']
    if cantidad >= 12:
        return p['precio_docena']
    return p['precio_feria']


def a_notas(semanal, rnd):
    """Reparte las ventas semanales en notas de venta (como las reales en papel)."""
    por_semana = defaultdict(list)
    for p, lunes, vendido, _ in semanal:
        if vendido > 0:
            por_semana[lunes].append((p, vendido))
    notas, num = [], 0
    for lunes in sorted(por_semana):
        n_notas = max(3, int(rnd.gauss(22, 5)))
        ids = []
        for _ in range(n_notas):
            num += 1
            dia = lunes + timedelta(days=rnd.randint(0, 5))   # lunes a sábado
            ids.append((f'NV-PRUEBA-{num:05d}', dia))
        for p, vendido in por_semana[lunes]:
            partes = min(vendido, rnd.choice([1, 1, 2, 2, 3]))
            cortes = sorted(rnd.sample(range(1, vendido), partes - 1)) if partes > 1 else []
            trozos = [b - a for a, b in zip([0] + cortes, cortes + [vendido])]
            for q in trozos:
                nro, dia = rnd.choice(ids)
                notas.append(dict(fecha=dia.isoformat(), nro_nota=nro, sku=p['sku'], producto=p['nombre'],
                                  cantidad=q, precio_unitario=precio_unitario(p, q),
                                  cliente='CLIENTE DE PRUEBA', origen='PRUEBA'))
    notas.sort(key=lambda r: (r['fecha'], r['nro_nota'], r['sku']))
    return notas


def escribir_csv(path, filas, campos):
    with open(path, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=campos)
        w.writeheader()
        for r in filas:
            w.writerow({k: r.get(k, '') for k in campos})


def plantilla(path, prods):
    wb = openpyxl.Workbook()
    ws = wb.active; ws.title = 'Ventas'
    cab = ['fecha', 'nro_nota', 'sku', 'producto', 'cantidad', 'precio_unitario', 'cliente', 'origen']
    ws.append(cab)
    from openpyxl.styles import Font, PatternFill
    for c in ws[1]:
        c.font = Font(bold=True, color='FFFFFF'); c.fill = PatternFill('solid', fgColor='0B4884')
    for col, w in zip('ABCDEFGH', [12, 14, 10, 45, 10, 16, 25, 10]):
        ws.column_dimensions[col].width = w
    ins = wb.create_sheet('Instrucciones')
    texto = [
        'CÓMO LLENAR ESTA PLANTILLA (una fila por cada producto de cada nota de venta)',
        'fecha: fecha de la nota en formato AAAA-MM-DD (ej. 2025-03-14).',
        'nro_nota: número impreso en la nota de venta (si no tiene, usa la fecha + un correlativo).',
        'sku: código del producto tal como está en la hoja Catalogo (ej. E00001).',
        'producto: nombre del producto (solo para control visual).',
        'cantidad: unidades vendidas de ese producto en esa nota (entero).',
        'precio_unitario: precio por unidad cobrado en esa nota, en bolivianos.',
        'cliente: nombre del cliente si figura; si no, deja "CONSUMIDOR FINAL".',
        'origen: escribe REAL en todas las filas.',
        'Guarda las fotos de las notas en una carpeta: son el respaldo de estos datos ante el tribunal.',
    ]
    for t in texto:
        ins.append([t])
    ins.column_dimensions['A'].width = 110
    cat = wb.create_sheet('Catalogo')
    cat.append(['sku', 'producto', 'categoria', 'precio_caja', 'precio_docena', 'precio_feria', 'unidades_caja'])
    for p in prods:
        cat.append([p['sku'], p['nombre'], p['categoria'], p['precio_caja'], p['precio_docena'],
                    p['precio_feria'], p['unidades_caja']])
    cat.column_dimensions['B'].width = 50
    wb.save(path)


def main():
    xlsx, salida = Path(sys.argv[1]), Path(sys.argv[2])
    salida.mkdir(parents=True, exist_ok=True)
    rnd = random.Random(SEMILLA)
    prods = completar(leer_catalogo(xlsx), rnd)
    for p in prods:
        p['datos_completados'] = ';'.join(p['completado'])
    escribir_csv(salida / 'catalogo_limpio.csv', prods,
                 ['sku', 'nombre', 'categoria', 'precio_caja', 'precio_docena', 'precio_feria', 'costo',
                  'unidades_caja', 'colores', 'datos_completados'])
    semanal = simular(prods, rnd)
    notas = a_notas(semanal, rnd)
    escribir_csv(salida / 'ventas_PRUEBA_notas.csv', notas,
                 ['fecha', 'nro_nota', 'sku', 'producto', 'cantidad', 'precio_unitario', 'cliente', 'origen'])
    # dataset semanal (misma agregación que hace WF-01 en n8n)
    agg = defaultdict(lambda: [0, 0.0])
    for n in notas:
        d = date.fromisoformat(n['fecha']); lunes = d - timedelta(days=d.weekday())
        a = agg[(n['sku'], lunes)]; a[0] += n['cantidad']; a[1] += n['cantidad'] * n['precio_unitario']
    filas = []
    for p, lunes, vendido, stock in semanal:
        u, imp = agg.get((p['sku'], lunes), [0, 0.0])
        filas.append(dict(sku=p['sku'], semana_inicio=lunes.isoformat(), unidades_vendidas=u, stock_cierre=stock,
                          precio_prom=round(imp / u, 2) if u else '', origen='PRUEBA'))
    escribir_csv(salida / 'ventas_PRUEBA_semanal.csv', filas,
                 ['sku', 'semana_inicio', 'unidades_vendidas', 'stock_cierre', 'precio_prom', 'origen'])
    ultimo = {p['sku']: s for p, l, v, s in semanal if l == ULTIMO_LUNES}
    escribir_csv(salida / 'stock_actual_PRUEBA.csv',
                 [dict(sku=k, cantidad=v, origen='PRUEBA') for k, v in ultimo.items()], ['sku', 'cantidad', 'origen'])
    plantilla(salida / 'plantilla_ventas_reales.xlsx', prods)
    tot_u = sum(n['cantidad'] for n in notas); tot_bs = sum(n['cantidad'] * n['precio_unitario'] for n in notas)
    print(f'Productos: {len(prods)} (con datos completados: {sum(1 for p in prods if p["completado"])})')
    print(f'Semanas simuladas: {SEMANAS} ({PRIMER_LUNES} a {ULTIMO_LUNES + timedelta(days=6)})')
    print(f'Notas de venta: {len({n["nro_nota"] for n in notas})}  líneas: {len(notas)}  '
          f'unidades: {tot_u}  importe: Bs {tot_bs:,.0f}')


if __name__ == '__main__':
    main()
