# SIPD – Sistema Integrado de Predicción de Demanda (LEANOVA Import)

Proyecto de grado: implementar un modelo de inteligencia artificial integrado con **Odoo 19** y
**n8n** que permita analizar información histórica de ventas e inventario y generar predicciones e
indicadores como apoyo a la toma de decisiones comerciales en una empresa importadora de Santa Cruz
de la Sierra. Se validó con las ventas reales
de LEANOVA Import (Santa Cruz de la Sierra, Bolivia), pero sirve para cualquier pyme que use Odoo.

## Manuales

| Manual | Para quién |
|---|---|
| [Manual de instalación](docs/manual_instalacion.md) | Instalar en Windows o macOS, cargar los datos, configurar n8n y el correo |
| [Manual de usuario](docs/manual_usuario.md) | Registrar ventas y usar el menú SIPD: predicciones, alertas y panel |
| [Manual técnico](docs/manual_tecnico.md) | Arquitectura, módulo de Odoo, flujos, modelo de IA, API, datos, pruebas y respaldo |

## Qué hace

1. **Odoo** guarda productos, ventas y existencias. El módulo `addons/sipd` agrega el dataset
   semanal, las predicciones, las alertas y la bitácora.
2. **n8n** (cada lunes) extrae las ventas de Odoo, arma el dataset semanal, pide las predicciones
   y envía por correo las alertas de quiebre de stock, sobrestock y baja rotación.
3. **Servicio de IA** (`ia-service`, FastAPI) estima la demanda de las próximas 4 semanas,
   clasifica la rotación y calcula la cantidad sugerida de reabastecimiento.

## El modelo

`ia-service/train.py` compara, con un corte temporal:

- Modelos: regresión lineal, Random Forest y XGBoost.
- Métodos simples: media móvil de 4 semanas y Croston (SBA), para ventas intermitentes.
- Referencias: pronóstico ingenuo (semana anterior) y pronóstico cero.

Hace la comparación **por producto** y, si el dataset tiene la columna `categoria`, también
**por categoría**, repartiendo el pronóstico entre productos según su participación de las
últimas 8 semanas. Usa el nivel por producto solo si mejora al pronóstico cero en al menos 5 %;
si no, usa el nivel por categoría. Con las 15 semanas de ventas reales de LEANOVA (79 % de las
combinaciones producto-semana sin ventas) el sistema elige el **nivel por categoría**.

## Requisitos

- Docker Desktop
- Python 3.10 o superior (solo para los scripts de carga)
- Git

En Windows los comandos equivalentes a `sipd.sh` están en el [Manual de instalación](docs/manual_instalacion.md#6-instalación-en-windows).

## Puesta en marcha

```bash
git clone https://github.com/yumiNina97/proyectogrado_importadora.git sipd
cd sipd
cp .env.example .env              # completar las claves; ODOO_DB=leanova_real
./sipd.sh iniciar                 # PostgreSQL, Odoo, n8n y servicio de IA
./sipd.sh cargar-reales           # base leanova_real: catálogo unificado y ventas reales
./sipd.sh entrenar-reales         # entrena y elige el método (corte 2026-11-02)
./sipd.sh configurar-n8n          # usuario técnico, clave de API y flujos
./sipd.sh pruebas-ia              # 23 pruebas unitarias
./sipd.sh medir-reales            # tiempo de respuesta de /predict (RNF01)
./sipd.sh reentrenar              # exporta las ventas de Odoo y vuelve a entrenar
./sipd.sh                         # lista de todos los comandos
```

## Datos

| Archivo | Contenido |
|---|---|
| `datos/catalogo_unificado.csv` | 177 productos: códigos del cuaderno (ZAP, ROP, BAN…) y códigos V de las notas sin equivalente |
| `datos/ventas_reales_unificadas.csv` | Ventas reales: notas mayoristas y cuaderno de pedidos minoristas (clientes con código) |
| `ia-service/datos/ventas_reales_semanal.csv` | Dataset semanal: 164 productos x 15 semanas (10/08 a 16/11/2026) |
| `datos/equivalencias_notas_cuaderno.csv` | Equivalencia entre los códigos V de las notas y los del cuaderno |
| `*PRUEBA*` | Datos simulados solo para montar y probar el sistema |

Los archivos originales con nombres de clientes no se publican (ver `.gitignore`).
`scripts/convertir_ventas_reales.py` los convierte en los archivos de arriba.

## Estructura

```
addons/sipd/     módulo de Odoo
ia-service/      servicio de IA: features.py, referencias.py, rules.py, train.py, main.py, tests/
n8n/             flujos WF-01 a WF-04
scripts/         carga de datos en Odoo, conversión de ventas y medición de tiempos
datos/           catálogos y ventas
pruebas/         registro de pruebas
docs/            manuales de instalación, de usuario y técnico
sipd.sh          atajos para macOS
```
