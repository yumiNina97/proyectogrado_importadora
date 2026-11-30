"""Reglas de negocio: stock de seguridad, reabastecimiento y alertas."""
import math


def stock_seguridad(sigma_semanal: float, lead_time_sem: int,
                    z: float = 1.65) -> float:
    return z * sigma_semanal * math.sqrt(lead_time_sem)


def punto_reorden(demanda_semanal: float, lead_time_sem: int,
                  ss: float) -> float:
    return demanda_semanal * lead_time_sem + ss


def cantidad_sugerida(demanda_horizonte: float, ss: float, stock: float,
                      en_transito: float = 0.0) -> float:
    return max(0.0, demanda_horizonte + ss - stock - en_transito)


def clasificar_alerta(stock: float, demanda_semanal: float,
                      lead_time_sem: int, cobertura_max_sem: int = 26):
    if demanda_semanal <= 0:
        return "BAJA_ROTACION" if stock > 0 else None
    cobertura = stock / demanda_semanal
    if cobertura < lead_time_sem:
        return "QUIEBRE_INMINENTE"
    if cobertura > cobertura_max_sem:
        return "SOBRESTOCK"
    return None
