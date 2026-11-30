"""Entrenamiento y comparación de modelos (SIPD).

Uso (dentro del contenedor o con Python local):
    python train.py datos/ventas_semanal.csv            # corte automático (último 20 %)
    python train.py datos/ventas_semanal.csv 2026-06-01  # corte manual

Compara, por producto y semana, los modelos de aprendizaje automático (regresión lineal,
Random Forest y XGBoost) con dos métodos simples (media móvil de 4 semanas y Croston/SBA)
y con dos referencias (pronóstico ingenuo y pronóstico cero). Si el CSV tiene la columna
"categoria", repite la comparación con las ventas sumadas por categoría y evalúa el
pronóstico por categoría repartido entre los productos según su participación.

Nivel que se usa en /predict:
  - "producto": si el mejor método por producto mejora el RMSE del pronóstico cero
    en al menos MEJORA_MINIMA (5 %).
  - "categoria": si no, y el mejor método por categoría mejora en al menos 5 % a las
    referencias de su nivel (ingenuo y cero).
  - Si ninguno lo logra, se usa el mejor método por producto y se deja una advertencia.
"""
import json
import sys
from datetime import datetime
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error
from features import FEATURES, limpiar, crear_caracteristicas
from referencias import media_movil, croston_sba, agregar_por_categoria, participacion

try:
    from xgboost import XGBRegressor
except ImportError:      # se instala en el entorno de entrenamiento
    XGBRegressor = None

MODELOS_DIR = Path("models")
MEJORA_MINIMA = 0.05
INGENUO = "Pronostico ingenuo (semana anterior)"
CERO = "Pronostico cero"
MEDIA = "Media movil 4 semanas"
CROSTON = "Croston (SBA)"


def mape(y, p):
    m = y > 0            # se excluyen periodos con ventas = 0
    if not m.any():
        return 0.0
    return float(np.mean(np.abs((y[m] - p[m]) / y[m])) * 100)


def metricas(y, p):
    return dict(mae=round(float(mean_absolute_error(y, p)), 3),
                rmse=round(float(np.sqrt(mean_squared_error(y, p))), 3),
                mape=round(mape(y, p), 2))


def corte_automatico(df, proporcion_prueba=0.2):
    semanas = sorted(df["semana_inicio"].unique())
    return str(pd.Timestamp(semanas[int(len(semanas) * (1 - proporcion_prueba))]).date())


def _modelos():
    m = {"Regresion lineal (base)": LinearRegression(),
         "Random Forest": RandomForestRegressor(n_estimators=300, random_state=42, n_jobs=-1)}
    if XGBRegressor:
        m["XGBoost"] = XGBRegressor(n_estimators=400, learning_rate=0.05,
                                    max_depth=5, subsample=0.8, random_state=42)
    return m


def _simples(base, test):
    """Media móvil y Croston calculados con las ventas anteriores a cada semana de prueba."""
    series = {s: g.set_index("semana_inicio")["unidades_vendidas"] for s, g in base.groupby("sku")}
    mm, cr = [], []
    for sku, sem in zip(test["sku"], test["semana_inicio"]):
        previas = series[sku][series[sku].index < sem].values
        mm.append(media_movil(previas, 4))
        cr.append(croston_sba(previas))
    return np.array(mm), np.array(cr)


def comparar(df_raw: pd.DataFrame, corte: str):
    """Entrena y evalúa todos los métodos con un mismo corte temporal."""
    base = limpiar(df_raw)
    df = crear_caracteristicas(base.copy())
    train = df[df.semana_inicio < corte]
    test = df[df.semana_inicio >= corte]
    y = test["unidades_vendidas"].values
    resultados = {INGENUO: metricas(y, test["lag_1"].values),
                  CERO: metricas(y, np.zeros(len(y)))}
    ajustados, predicciones = {}, {}
    for nombre, m in _modelos().items():
        m.fit(train[FEATURES], train["unidades_vendidas"])
        p = np.clip(m.predict(test[FEATURES]), 0, None)
        resultados[nombre], ajustados[nombre], predicciones[nombre] = metricas(y, p), m, p
    mm, cr = _simples(base, test)
    resultados[MEDIA], predicciones[MEDIA] = metricas(y, mm), mm
    resultados[CROSTON], predicciones[CROSTON] = metricas(y, cr), cr
    candidatos = [k for k in resultados if not k.startswith("Pronostico")]
    mejor = min(candidatos, key=lambda k: resultados[k]["rmse"])
    return dict(base=base, train=train, test=test, resultados=resultados, modelos=ajustados,
                predicciones=predicciones, mejor=mejor)


def _tipo(nombre):
    return {MEDIA: "media_movil", CROSTON: "croston"}.get(nombre, "ml")


def _mejora(rmse, referencia):
    return 1 - rmse / referencia if referencia > 0 else 0.0


def entrenar(df_raw: pd.DataFrame, corte: str = None):
    corte = corte or corte_automatico(crear_caracteristicas(limpiar(df_raw)))
    prod = comparar(df_raw, corte)
    resultados, mejor = prod["resultados"], prod["mejor"]
    mejora_prod = _mejora(resultados[mejor]["rmse"], resultados[CERO]["rmse"])

    cat_info, cat_artefacto, nivel = None, None, "producto"
    advertencia = None
    if "categoria" in df_raw.columns and df_raw["categoria"].notna().any():
        base = prod["base"]
        cat = comparar(agregar_por_categoria(base), corte)
        rc, mc = cat["resultados"], cat["mejor"]
        mejora_cat = min(_mejora(rc[mc]["rmse"], rc[INGENUO]["rmse"]), _mejora(rc[mc]["rmse"], rc[CERO]["rmse"]))
        # pronóstico por categoría repartido entre productos, evaluado por producto
        piv_p = base.pivot_table(index="semana_inicio", columns="sku", values="unidades_vendidas",
                                 aggfunc="sum").fillna(0)
        cat_de = base.drop_duplicates("sku").set_index("sku")["categoria"]
        piv_c = piv_p.T.groupby(cat_de).sum().T
        p_cat = dict(zip(zip(cat["test"]["sku"], cat["test"]["semana_inicio"]), cat["predicciones"][mc]))
        test = prod["test"]
        rep = []
        for sku, sem in zip(test["sku"], test["semana_inicio"]):
            c = cat_de[sku]
            antes = piv_p.index < sem
            rep.append(p_cat.get((c, sem), 0.0) * participacion(piv_p.loc[antes, sku].values,
                                                                piv_c.loc[antes, c].values))
        m_rep = metricas(test["unidades_vendidas"].values, np.array(rep))
        cat_info = {"mejor": mc, "comparacion": rc, "mejora_sobre_referencias": round(mejora_cat, 3),
                    "repartido_por_producto": m_rep, "categorias": int(cat["base"]["sku"].nunique())}
        cat_artefacto = {"algoritmo": mc, "tipo": _tipo(mc), "modelo": cat["modelos"].get(mc)}
        if mejora_prod < MEJORA_MINIMA and mejora_cat >= MEJORA_MINIMA:
            nivel = "categoria"
    if nivel == "producto" and mejora_prod < MEJORA_MINIMA:
        advertencia = ("Ningún método supera con claridad al pronóstico cero: "
                       "conviene acumular más semanas de ventas antes de confiar en el pronóstico por producto.")

    if nivel == "categoria":
        algoritmo = f"{cat_artefacto['algoritmo']} por categoria (repartido por participacion)"
        metricas_vigentes = cat_info["repartido_por_producto"]
    else:
        algoritmo, metricas_vigentes = mejor, resultados[mejor]

    MODELOS_DIR.mkdir(exist_ok=True)
    version = datetime.now().strftime("%Y%m%d-%H%M")
    info = {"version": version, "algoritmo": algoritmo, "nivel": nivel, "corte": corte,
            "filas_entrenamiento": int(len(prod["train"])), "filas_prueba": int(len(prod["test"])),
            "productos": int(prod["base"]["sku"].nunique()), "metricas": metricas_vigentes,
            "mejor_por_producto": mejor, "mejora_sobre_cero": round(mejora_prod, 3),
            "comparacion": resultados, "categoria": cat_info, "advertencia": advertencia}
    joblib.dump({"modelo": prod["modelos"].get(mejor), "tipo": _tipo(mejor), "columnas": FEATURES,
                 "nivel": nivel, "categoria": cat_artefacto,
                 "metricas": metricas_vigentes, "info": info},
                MODELOS_DIR / "modelo_v1.joblib")
    (MODELOS_DIR / "metricas.json").write_text(json.dumps(info, indent=2, ensure_ascii=False))
    return mejor, resultados, info


def _tabla(resultados):
    print(f"  {'Método':40s} {'MAE':>8s} {'RMSE':>8s} {'MAPE %':>8s}")
    for n, r in resultados.items():
        print(f"  {n:40s} {r['mae']:8.3f} {r['rmse']:8.3f} {r['mape']:8.2f}")


if __name__ == "__main__":
    datos = pd.read_csv(sys.argv[1])
    mejor, resultados, info = entrenar(datos, sys.argv[2] if len(sys.argv) > 2 else None)
    print(f"Corte temporal: {info['corte']}  (entrenamiento {info['filas_entrenamiento']} filas, "
          f"prueba {info['filas_prueba']} filas, {info['productos']} productos)")
    print("\nPor producto:")
    _tabla(resultados)
    print(f"  Mejor método por producto: {mejor} (mejora sobre el pronóstico cero: "
          f"{info['mejora_sobre_cero']:.1%})")
    if info["categoria"]:
        c = info["categoria"]
        print(f"\nPor categoría ({c['categorias']} categorías):")
        _tabla(c["comparacion"])
        r = c["repartido_por_producto"]
        print(f"  Mejor método por categoría: {c['mejor']} (mejora sobre ingenuo y cero: "
              f"{c['mejora_sobre_referencias']:.1%})")
        print(f"  Repartido entre productos: MAE {r['mae']:.3f}  RMSE {r['rmse']:.3f}  MAPE {r['mape']:.2f}")
    print(f"\nNivel usado en /predict: {info['nivel']} -> {info['algoritmo']}")
    if info["advertencia"]:
        print("AVISO:", info["advertencia"])
    print("Modelo guardado en models/modelo_v1.joblib")
