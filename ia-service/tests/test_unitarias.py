"""Pruebas unitarias del servicio de IA (SIPD). Ejecutar: python -m pytest -v tests"""
import math
import numpy as np
import pandas as pd
import pytest

from features import limpiar, crear_caracteristicas
from rules import stock_seguridad, punto_reorden, cantidad_sugerida, clasificar_alerta


def serie(n=12, sku="A", inicio="2026-01-05", ventas=None, stock=None, precio=None):
    fechas = pd.date_range(inicio, periods=n, freq="W-MON")
    ventas = ventas if ventas is not None else list(range(1, n + 1))
    return pd.DataFrame({"sku": sku, "semana_inicio": fechas.strftime("%Y-%m-%d"),
                         "unidades_vendidas": ventas,
                         "stock_cierre": stock if stock is not None else [50] * n,
                         "precio_prom": precio if precio is not None else [10.0] * n})


# ---------- features.py ----------
def test_ut01_limpiar_elimina_duplicados():
    df = pd.concat([serie(5), serie(5).iloc[[2]]])
    assert len(limpiar(df)) == 5


def test_ut02_limpiar_recorta_ventas_negativas():
    df = serie(4, ventas=[3, -2, 5, 1])
    assert limpiar(df)["unidades_vendidas"].min() == 0


def test_ut03_limpiar_completa_stock_nulo():
    df = serie(4, stock=[None, 20, None, 15])
    s = limpiar(df)["stock_cierre"].tolist()
    assert s == [0, 20, 20, 15]


def test_ut04_rezago_corresponde_a_semana_anterior():
    df = crear_caracteristicas(limpiar(serie(12)))
    fila = df.iloc[-1]
    assert fila["lag_1"] == 11 and fila["lag_4"] == 8 and fila["lag_8"] == 4


def test_ut05_media_movil_sin_fuga_de_informacion():
    df = crear_caracteristicas(limpiar(serie(12)))
    fila = df.iloc[-1]                       # semana 12: media de las semanas 8 a 11
    assert fila["media_4"] == pytest.approx(np.mean([8, 9, 10, 11]))


def test_ut06_conserva_semanas_sin_precio():
    precios = [10.0] * 12
    precios[10] = None                       # semana sin ventas registradas: precio vacío
    df = crear_caracteristicas(limpiar(serie(12, precio=precios)))
    assert pd.Timestamp("2026-03-16") in set(df["semana_inicio"])


def test_ut07_variables_de_calendario():
    df = crear_caracteristicas(limpiar(serie(12)))
    assert df["sem_sin"].between(-1, 1).all() and df["sem_cos"].between(-1, 1).all()
    assert set(df["mes"]) <= set(range(1, 13)) and set(df["trimestre"]) <= {1, 2, 3, 4}


def test_ut08_historial_corto_no_genera_filas():
    assert crear_caracteristicas(limpiar(serie(8))).empty


# ---------- rules.py ----------
def test_ut09_stock_de_seguridad():
    assert stock_seguridad(10, 4) == pytest.approx(1.65 * 10 * 2)


def test_ut10_punto_de_reorden():
    assert punto_reorden(5, 6, 3) == 33


def test_ut11_cantidad_sugerida_nunca_negativa():
    assert cantidad_sugerida(10, 2, 100) == 0
    assert cantidad_sugerida(40, 5, 20, en_transito=5) == 20


def test_ut12_alerta_quiebre_inminente():
    assert clasificar_alerta(stock=10, demanda_semanal=5, lead_time_sem=6) == "QUIEBRE_INMINENTE"


def test_ut13_alerta_sobrestock():
    assert clasificar_alerta(stock=300, demanda_semanal=5, lead_time_sem=6) == "SOBRESTOCK"


def test_ut14_alerta_baja_rotacion_y_sin_alerta():
    assert clasificar_alerta(stock=20, demanda_semanal=0, lead_time_sem=6) == "BAJA_ROTACION"
    assert clasificar_alerta(stock=60, demanda_semanal=5, lead_time_sem=6) is None


# ---------- train.py ----------
def test_ut15_mape_excluye_semanas_sin_ventas():
    from train import mape
    y = np.array([0, 10, 20]); p = np.array([5, 12, 18])
    assert mape(y, p) == pytest.approx(15.0)


def test_ut16_entrenamiento_division_temporal_y_seleccion(tmp_path, monkeypatch):
    import train
    monkeypatch.setattr(train, "MODELOS_DIR", tmp_path)
    rng = np.random.default_rng(1)
    df = pd.concat([serie(60, sku=f"P{i}", ventas=list(rng.poisson(8, 60))) for i in range(5)])
    mejor, res, info = train.entrenar(df, "2026-11-30")
    assert "Pronostico ingenuo (semana anterior)" in res and mejor in res
    assert mejor == min((k for k in res if not k.startswith("Pronostico")), key=lambda k: res[k]["rmse"])
    assert (tmp_path / "modelo_v1.joblib").exists() and (tmp_path / "metricas.json").exists()


# ---------- main.py ----------
def test_ut17_solicitud_invalida_es_rechazada():
    from pydantic import ValidationError
    import main
    with pytest.raises(ValidationError):
        main.PredictRequest(sku="A", stock_actual=5, historial=[])
    with pytest.raises(ValidationError):
        main.PredictRequest(sku="A", stock_actual=-1, historial=serie(10)[["semana_inicio", "unidades_vendidas", "stock_cierre"]].to_dict("records"))


def test_ut18_prediccion_no_negativa_por_semana(tmp_path, monkeypatch):
    import joblib, train, main
    monkeypatch.setattr(train, "MODELOS_DIR", tmp_path)
    rng = np.random.default_rng(2)
    df = pd.concat([serie(60, sku=f"P{i}", ventas=list(rng.poisson(6, 60))) for i in range(5)])
    train.entrenar(df, "2026-11-30")
    monkeypatch.setattr(main, "ARTEFACTO", joblib.load(tmp_path / "modelo_v1.joblib"))
    h = serie(20, ventas=list(rng.poisson(6, 20)))
    r = main.predict(main.PredictRequest(sku="A", horizonte_semanas=4, stock_actual=5,
                                         historial=h[["semana_inicio", "unidades_vendidas", "stock_cierre"]].to_dict("records")))
    assert len(r.demanda_estimada) == 4 and min(r.demanda_estimada) >= 0
    assert r.rotacion in ("Alta", "Media", "Baja") and r.cantidad_sugerida >= 0
    ev = main.evaluate()
    assert {"mae", "rmse", "mape"} <= set(ev)


# ---------- referencias.py y nivel de categoría ----------
def test_ut19_referencias_media_movil_y_croston():
    from referencias import media_movil, croston_sba
    assert media_movil([1, 2, 3, 4, 5], 4) == pytest.approx(3.5)
    assert media_movil([], 4) == 0
    assert croston_sba([0, 0, 0]) == 0
    # primera venta 4 tras 2 semanas; luego 6 tras 3 semanas -> 0,95 * 4,2 / 2,1
    assert croston_sba([0, 4, 0, 0, 6], alfa=0.1) == pytest.approx(1.9)


def test_ut20_agregacion_por_categoria_y_participacion():
    from referencias import agregar_por_categoria, participacion
    a = serie(10, sku="A", ventas=[1] * 10).assign(categoria="Baño")
    b = serie(10, sku="B", ventas=[3] * 10).assign(categoria="Baño")
    c = agregar_por_categoria(limpiar(pd.concat([a, b])))
    assert set(c["sku"]) == {"Baño"} and (c["unidades_vendidas"] == 4).all()
    assert participacion([1] * 10, [4] * 10) == pytest.approx(0.25)
    assert participacion([0] * 8, [0] * 8) == 0


def test_ut21_entrenamiento_compara_referencias_y_categoria(tmp_path, monkeypatch):
    import train
    monkeypatch.setattr(train, "MODELOS_DIR", tmp_path)
    rng = np.random.default_rng(3)
    df = pd.concat([serie(40, sku=f"P{i}", ventas=list(rng.poisson(1, 40))).assign(categoria=f"C{i % 2}")
                    for i in range(6)])
    mejor, res, info = train.entrenar(df, "2026-09-07")
    assert {"Pronostico cero", "Media movil 4 semanas", "Croston (SBA)"} <= set(res)
    assert info["categoria"] and info["categoria"]["categorias"] == 2
    assert info["nivel"] in ("producto", "categoria")
    assert {"mae", "rmse", "mape"} <= set(info["categoria"]["repartido_por_producto"])


def _artefacto_categoria():
    from features import FEATURES
    return {"nivel": "categoria", "tipo": "media_movil", "modelo": None, "columnas": FEATURES,
            "categoria": {"algoritmo": "Media movil 4 semanas", "tipo": "media_movil", "modelo": None},
            "metricas": {"mae": 0, "rmse": 0, "mape": 0}, "info": {}}


def test_ut22_prediccion_por_categoria_reparte_por_participacion(monkeypatch):
    import main
    monkeypatch.setattr(main, "ARTEFACTO", _artefacto_categoria())
    h = serie(12, ventas=[2] * 12)
    hc = h[["semana_inicio"]].assign(unidades_vendidas=8)
    r = main.predict(main.PredictRequest(
        sku="A", horizonte_semanas=4, stock_actual=0, categoria="Baño",
        historial=h[["semana_inicio", "unidades_vendidas", "stock_cierre"]].to_dict("records"),
        historial_categoria=hc.to_dict("records")))
    assert r.nivel == "categoria" and r.demanda_estimada == [2.0, 2.0, 2.0, 2.0]   # 8 x 25 %


def test_ut23_sin_historial_de_categoria_usa_nivel_producto(monkeypatch):
    import main
    monkeypatch.setattr(main, "ARTEFACTO", _artefacto_categoria())
    h = serie(12, ventas=[2] * 12)
    r = main.predict(main.PredictRequest(sku="A", horizonte_semanas=4, stock_actual=0,
                                         historial=h[["semana_inicio", "unidades_vendidas", "stock_cierre"]].to_dict("records")))
    assert r.nivel == "producto" and r.demanda_estimada == [2.0, 2.0, 2.0, 2.0]
