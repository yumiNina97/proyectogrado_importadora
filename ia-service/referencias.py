"""Pronósticos de referencia y reparto por categoría (SIPD).

Con ventas intermitentes (muchas semanas en cero) un modelo solo es útil si supera
a métodos simples. Este módulo calcula esos métodos y la participación de cada
producto en su categoría, que sirve para repartir un pronóstico por categoría.
"""
import numpy as np
import pandas as pd


def media_movil(ventas, ventana=4):
    """Promedio de las últimas `ventana` semanas (0 si no hay historial)."""
    v = np.asarray(ventas, dtype=float)[-ventana:]
    return float(v.mean()) if len(v) else 0.0


def croston_sba(ventas, alfa=0.1):
    """Método de Croston con la corrección de Syntetos y Boylan (SBA).
    Devuelve la demanda semanal esperada a partir de las ventas observadas."""
    tamano = intervalo = None
    q = 1
    for x in np.asarray(ventas, dtype=float):
        if x > 0:
            if tamano is None:
                tamano, intervalo = x, q
            else:
                tamano += alfa * (x - tamano)
                intervalo += alfa * (q - intervalo)
            q = 1
        else:
            q += 1
    if tamano is None:
        return 0.0
    return float((1 - alfa / 2) * tamano / intervalo)


def agregar_por_categoria(df: pd.DataFrame) -> pd.DataFrame:
    """Suma las ventas semanales de los productos de cada categoría.
    La categoría ocupa el lugar del sku para reutilizar features.py."""
    g = (df.groupby(["categoria", "semana_inicio"], as_index=False)
           .agg(unidades_vendidas=("unidades_vendidas", "sum")))
    g = g.rename(columns={"categoria": "sku"})
    g["stock_cierre"] = 0.0
    return g


def participacion(ventas_producto, ventas_categoria, ventana=8):
    """Parte de la categoría que corresponde al producto en las últimas `ventana` semanas."""
    p = float(np.sum(np.asarray(ventas_producto, dtype=float)[-ventana:]))
    c = float(np.sum(np.asarray(ventas_categoria, dtype=float)[-ventana:]))
    return p / c if c > 0 else 0.0
