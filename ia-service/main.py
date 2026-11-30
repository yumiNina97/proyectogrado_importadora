"""Servicio de IA del SIPD (FastAPI)."""
import json
import os
from datetime import date
from pathlib import Path
from typing import List, Optional

import joblib
import pandas as pd
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from features import limpiar, crear_caracteristicas
from referencias import media_movil, croston_sba, participacion
from rules import stock_seguridad, cantidad_sugerida, clasificar_alerta

MODELO = Path(os.getenv("MODEL_PATH", "models/modelo_v1.joblib"))
app = FastAPI(title="SIPD - Servicio de IA", version="1.1")
ARTEFACTO = joblib.load(MODELO) if MODELO.exists() else None
HISTORIAL_MINIMO = 9          # 8 semanas para rezagos/ventanas + la semana base


class Venta(BaseModel):
    semana_inicio: date
    unidades_vendidas: float = Field(ge=0)
    stock_cierre: float = 0


class VentaCategoria(BaseModel):
    semana_inicio: date
    unidades_vendidas: float = Field(ge=0)


class PredictRequest(BaseModel):
    sku: str
    horizonte_semanas: int = Field(4, ge=1, le=12)
    lead_time_semanas: int = Field(6, ge=1)
    stock_actual: float = Field(ge=0)
    historial: List[Venta] = Field(min_length=HISTORIAL_MINIMO)
    # opcionales: los envía Odoo para pronosticar por categoría y repartir por participación
    categoria: Optional[str] = None
    historial_categoria: Optional[List[VentaCategoria]] = None


class PredictResponse(BaseModel):
    sku: str
    demanda_estimada: List[float]
    rotacion: str
    cantidad_sugerida: float
    alerta: Optional[str] = None
    nivel: Optional[str] = None


def _modelo():
    if ARTEFACTO is None:
        raise HTTPException(503, "No hay modelo entrenado: ejecute train.py")
    return ARTEFACTO


@app.get("/health")
def health():
    if ARTEFACTO is None:
        return {"estado": "sin_modelo", "metricas": None}
    return {"estado": "ok", "nivel": ARTEFACTO.get("nivel", "producto"), "metricas": ARTEFACTO["metricas"]}


@app.get("/evaluate")
def evaluate():
    a = _modelo()
    info = a.get("info", {})
    return {"version": info.get("version"), "algoritmo": info.get("algoritmo"),
            "nivel": info.get("nivel", "producto"), **a["metricas"],
            "comparacion": info.get("comparacion"), "categoria": info.get("categoria"),
            "advertencia": info.get("advertencia")}


def pronosticar(hist: pd.DataFrame, clave: str, horizonte: int, estrategia: dict, stock: float = 0.0):
    """Pronóstico de `horizonte` semanas para una serie semanal (de un producto o de una categoría)."""
    tipo = estrategia.get("tipo", "ml")
    ventas = hist.sort_values("semana_inicio")["unidades_vendidas"].values
    if tipo == "media_movil":
        return [round(media_movil(ventas, 4), 2)] * horizonte
    if tipo == "croston":
        return [round(croston_sba(ventas), 2)] * horizonte
    hist = hist[["semana_inicio", "unidades_vendidas"]].copy()
    hist["sku"], hist["stock_cierre"] = clave, stock
    estimaciones = []
    # pronóstico recursivo: cada semana estimada alimenta la siguiente
    for _ in range(horizonte):
        sig = hist.semana_inicio.max() + pd.Timedelta(weeks=1)
        nueva = {"sku": clave, "semana_inicio": sig, "unidades_vendidas": 0.0, "stock_cierre": stock}
        hist = pd.concat([hist, pd.DataFrame([nueva])], ignore_index=True)
        X = crear_caracteristicas(limpiar(hist.copy())).tail(1)
        X = X[estrategia["columnas"]]
        y = max(0.0, float(estrategia["modelo"].predict(X)[0]))
        hist.loc[hist.index[-1], "unidades_vendidas"] = y
        estimaciones.append(round(y, 2))
    return estimaciones


@app.post("/predict", response_model=PredictResponse)
def predict(req: PredictRequest):
    a = _modelo()
    hist = pd.DataFrame([v.model_dump() for v in req.historial])
    hist["semana_inicio"] = pd.to_datetime(hist["semana_inicio"])
    nivel = "producto"
    if (a.get("nivel") == "categoria" and a.get("categoria")
            and req.historial_categoria and len(req.historial_categoria) >= HISTORIAL_MINIMO):
        hc = pd.DataFrame([v.model_dump() for v in req.historial_categoria])
        hc["semana_inicio"] = pd.to_datetime(hc["semana_inicio"])
        hc = hc.groupby("semana_inicio", as_index=False)["unidades_vendidas"].sum()
        estrategia = dict(a["categoria"], columnas=a["columnas"])
        dem_cat = pronosticar(hc, req.categoria or "categoria", req.horizonte_semanas, estrategia)
        unidas = hc.merge(hist[["semana_inicio", "unidades_vendidas"]], on="semana_inicio",
                          how="left", suffixes=("_cat", "")).fillna(0)
        cuota = participacion(unidas["unidades_vendidas"].values, unidas["unidades_vendidas_cat"].values)
        estimaciones = [round(d * cuota, 2) for d in dem_cat]
        nivel = "categoria"
    else:
        estimaciones = pronosticar(hist, req.sku, req.horizonte_semanas,
                                   {"tipo": a.get("tipo", "ml"), "modelo": a["modelo"], "columnas": a["columnas"]},
                                   req.stock_actual)
    sigma = float(hist.unidades_vendidas.tail(8).std() or 0)
    ss = stock_seguridad(sigma, req.lead_time_semanas)
    d_sem = sum(estimaciones) / len(estimaciones)
    # umbrales parametrizables, definidos con la empresa
    rotacion = "Alta" if d_sem >= 20 else "Media" if d_sem >= 5 else "Baja"
    sugerida = cantidad_sugerida(sum(estimaciones), ss, req.stock_actual)
    alerta = clasificar_alerta(req.stock_actual, d_sem, req.lead_time_semanas)
    return PredictResponse(sku=req.sku, demanda_estimada=estimaciones, rotacion=rotacion,
                           cantidad_sugerida=round(sugerida, 1), alerta=alerta, nivel=nivel)
