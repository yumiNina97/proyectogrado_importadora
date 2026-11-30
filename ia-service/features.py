"""Preparación de datos e ingeniería de características (SIPD)."""
import numpy as np
import pandas as pd

LAGS = [1, 2, 4, 8]          # semanas
VENTANAS = [4, 8]            # semanas
FEATURES = ([f"lag_{k}" for k in LAGS]
            + [f"{n}_{w}" for w in VENTANAS for n in ("media", "desv")]
            + ["sem_sin", "sem_cos", "mes", "trimestre"])


def limpiar(df: pd.DataFrame) -> pd.DataFrame:
    df = df.drop_duplicates(subset=["sku", "semana_inicio"]).copy()
    df["semana_inicio"] = pd.to_datetime(df["semana_inicio"])
    df["unidades_vendidas"] = df["unidades_vendidas"].clip(lower=0)
    df["stock_cierre"] = pd.to_numeric(df["stock_cierre"], errors="coerce")
    df["stock_cierre"] = (df.groupby("sku")["stock_cierre"]
                          .ffill().fillna(0))
    return df.sort_values(["sku", "semana_inicio"]).reset_index(drop=True)


def crear_caracteristicas(df: pd.DataFrame) -> pd.DataFrame:
    g = df.groupby("sku")["unidades_vendidas"]
    for k in LAGS:
        df[f"lag_{k}"] = g.shift(k)
    # ventas desplazadas una semana: evita fuga de información
    base = g.shift(1)
    for w in VENTANAS:
        grp = base.groupby(df["sku"])
        df[f"media_{w}"] = grp.transform(lambda s: s.rolling(w).mean())
        df[f"desv_{w}"] = grp.transform(lambda s: s.rolling(w).std())
    sem = df["semana_inicio"].dt.isocalendar().week.astype(int)
    df["sem_sin"] = np.sin(2 * np.pi * sem / 52)
    df["sem_cos"] = np.cos(2 * np.pi * sem / 52)
    df["mes"] = df["semana_inicio"].dt.month
    df["trimestre"] = df["semana_inicio"].dt.quarter
    return df.dropna(subset=FEATURES)
