# Manual técnico del SIPD

Describe la arquitectura, los componentes, el modelo de inteligencia artificial, la API, los datos
y las pruebas del sistema, para quien deba mantenerlo o adaptarlo a otra empresa. La instalación
está en el [Manual de instalación](manual_instalacion.md) y el uso diario en el
[Manual de usuario](manual_usuario.md).

## 1. Arquitectura

```
 Personal de ventas ──► Odoo 19 (Ventas, Inventario, módulo SIPD) ◄──► PostgreSQL 16
                              ▲            │ API JSON-2 (clave de API)
                              │            ▼
 Administrador ◄── correo ── n8n (WF-01 a WF-04, cada lunes 02:00)
                                           │ HTTP JSON
                                           ▼
                              Servicio de IA (FastAPI: /health, /predict, /evaluate)
```

- Los cuatro servicios se definen en `docker-compose.yml` y se comunican en la red privada de
  Docker. El servicio de IA solo publica el puerto 8000 para las pruebas de rendimiento.
- PostgreSQL crea la base de n8n con su propio usuario (`init-db.sh`); Odoo arranca con
  `--db-filter=^leanova` para no abrir la base de n8n.
- Las credenciales se leen de `.env`, que no está en el repositorio.

## 2. Estructura del repositorio

| Ruta | Contenido |
|---|---|
| `addons/sipd/` | Módulo de Odoo: modelos, vistas, menús y permisos |
| `ia-service/features.py` | Limpieza de datos y variables del modelo |
| `ia-service/referencias.py` | Media móvil, Croston (SBA), agregación por categoría y participación |
| `ia-service/train.py` | Entrenamiento, comparación de métodos y selección del nivel |
| `ia-service/main.py` | API FastAPI |
| `ia-service/rules.py` | Stock de seguridad, punto de reorden, cantidad sugerida y alertas |
| `ia-service/tests/` | 23 pruebas unitarias (pytest) |
| `ia-service/datos/` | Datasets semanales para entrenar |
| `ia-service/models/` | Modelo entrenado (`modelo_v1.joblib`, no versionado) y `metricas.json` |
| `n8n/` | Flujos WF-01 a WF-03 y WF-04 en JSON |
| `scripts/` | Carga en Odoo, conversión de ventas, exportación del dataset, configuración de n8n y medición |
| `datos/` | Catálogos, ventas reales con clientes codificados y datos de prueba |
| `pruebas/registro_pruebas.xlsx` | Registro de casos de prueba |
| `sipd.sh` | Atajos de consola (macOS y Linux) |

## 3. Módulo de Odoo `sipd`

Depende de `sale_management` y `stock`. Versión 19.0.1.1.0.

| Modelo | Tabla | Campos principales |
|---|---|---|
| `sipd.dataset.semanal` | `sipd_dataset_semanal` | producto, SKU, semana (lunes), unidades vendidas, stock al cierre, precio promedio |
| `sipd.modelo` | `sipd_modelo` | versión, algoritmo, MAE, RMSE, MAPE, vigente |
| `sipd.prediccion` | `sipd_prediccion` | producto, categoría, modelo, semana objetivo, demanda por semana, demanda del horizonte, stock, rotación, cantidad sugerida, alerta |
| `sipd.alerta` | `sipd_alerta` | predicción, tipo, severidad (calculada), estado (pendiente/revisada) |
| `sipd.ejecucion` | `sipd_ejecucion` | flujo, inicio, fin, estado, registros, mensaje |

Métodos que llama n8n:

- `sipd.dataset.semanal.cargar(filas)`: inserta o actualiza las filas producto-semana.
- `sipd.dataset.semanal.historial(semanas=20, lead_time=6, horizonte=4, minimo=9)`: devuelve, por
  producto con al menos 9 semanas completas, la solicitud lista para `/predict`, incluida la
  categoría y las ventas semanales de esa categoría.
- `sipd.modelo.registrar(info)`: registra la versión del modelo que devuelve `/evaluate` y la marca como vigente.
- `sipd.prediccion.registrar(predicciones)`: guarda las predicciones de la semana y crea las alertas.
- `sipd.ejecucion.registrar(flujo, estado, …)`: bitácora de cada flujo.

Todas se invocan por la API JSON-2 de Odoo (`/json/2/<modelo>/<método>`) con la clave de API.

Permisos: el grupo **SIPD: Administrador de predicciones** ve el menú SIPD; el usuario técnico
`n8n@leanova.local` tiene ese grupo más Ventas e Inventario de usuario.

Tras cambiar el módulo: `./sipd.sh actualizar-modulo leanova_real`.

## 4. Flujos de n8n

| Flujo | Disparador | Pasos |
|---|---|---|
| WF-01 Extracción y consolidación | Lunes 02:00 o manual | Pedidos confirmados, líneas de venta, productos y existencias desde Odoo → agregación por producto y semana → `cargar` → bitácora |
| WF-02 Predicción | A continuación de WF-01 | `/evaluate` → registrar modelo → `historial` por producto → `/predict` por lotes → registrar predicciones |
| WF-03 Alertas | A continuación de WF-02 | Si hay alertas: resumen y correo → bitácora |
| WF-04 Control de errores | Error en cualquier flujo | Registrar el error en Odoo → correo al administrador |

Los flujos leen la configuración de variables de entorno (`ODOO_DB`, `ODOO_API_KEY`, `IA_URL`,
`SIPD_DESDE`, `SIPD_LEAD_TIME`, `SIPD_EMAIL_*`), por eso `N8N_BLOCK_ENV_ACCESS_IN_NODE=false`.

## 5. Servicio de IA

### 5.1 Variables (features.py)

| Variable | Descripción |
|---|---|
| `lag_1`, `lag_2`, `lag_4`, `lag_8` | Ventas 1, 2, 4 y 8 semanas antes |
| `media_4`, `media_8`, `desv_4`, `desv_8` | Media y desviación móviles de 4 y 8 semanas, desplazadas una semana (sin fuga de información) |
| `sem_sin`, `sem_cos` | Semana del año en codificación cíclica |
| `mes`, `trimestre` | Calendario |

La limpieza elimina duplicados producto-semana, recorta ventas negativas a cero, completa el
stock nulo con el último valor conocido y conserva las semanas sin ventas.

### 5.2 Entrenamiento (train.py)

```bash
docker compose run --rm ia-service python train.py <csv> [corte AAAA-MM-DD]
```

1. División temporal: semanas anteriores al corte para entrenar y posteriores para probar. Sin
   corte se usa el último 20 % de las semanas.
2. Métodos comparados por producto y semana:
   - Modelos: regresión lineal, Random Forest (300 árboles, `random_state=42`) y XGBoost
     (400 árboles, tasa 0,05, profundidad 5, `subsample=0.8`), con hiperparámetros fijos.
   - Métodos simples: media móvil de 4 semanas y Croston con corrección SBA (α = 0,1).
   - Referencias: pronóstico ingenuo (semana anterior) y pronóstico cero.
3. Métricas: MAE, RMSE y MAPE (solo semanas con ventas mayores a cero).
4. Si el CSV tiene la columna `categoria`, repite la comparación con las ventas sumadas por
   categoría y mide el error de repartir ese pronóstico entre productos según su participación de
   las últimas 8 semanas.
5. **Regla de selección del nivel:**
   - nivel **producto** si su mejor método reduce el RMSE del pronóstico cero en al menos 5 %;
   - si no, nivel **categoría** si su mejor método reduce en al menos 5 % el RMSE del ingenuo y
     del cero;
   - si ninguno cumple, el mejor método por producto, con una advertencia en `/evaluate`.
6. Guarda `models/modelo_v1.joblib` y `models/metricas.json` (versión, algoritmo, nivel, corte,
   comparación completa y advertencia).

Resultado con las ventas reales (30/11/2026, corte 02/11/2026, 656 filas de entrenamiento y 492
de prueba): por producto ningún método mejoró al pronóstico cero (RMSE 5,412 de Random Forest
frente a 5,413); por categoría Random Forest obtuvo RMSE 32,248, un 30 % menos que el pronóstico
cero y un 35 % menos que el ingenuo, por lo que el servicio usa el **nivel categoría**.

### 5.3 API

| Método y ruta | Descripción |
|---|---|
| `GET /health` | Estado del servicio, nivel y métricas del modelo cargado |
| `POST /predict` | Demanda de las próximas semanas, rotación, cantidad sugerida y alerta de un producto |
| `GET /evaluate` | Versión, algoritmo, nivel, métricas, comparación y advertencia del modelo |

`PredictRequest`:

| Campo | Tipo | Descripción |
|---|---|---|
| `sku` | texto | Código del producto |
| `horizonte_semanas` | entero 1–12 | Semanas a estimar (4) |
| `lead_time_semanas` | entero ≥ 1 | Tiempo de reposición (6) |
| `stock_actual` | número ≥ 0 | Existencias actuales |
| `historial` | lista (mín. 9) | `semana_inicio`, `unidades_vendidas`, `stock_cierre` |
| `categoria` | texto, opcional | Categoría del producto |
| `historial_categoria` | lista, opcional | `semana_inicio`, `unidades_vendidas` de la categoría |

`PredictResponse`: `sku`, `demanda_estimada` (lista), `rotacion` (Alta, Media o Baja),
`cantidad_sugerida`, `alerta` (QUIEBRE_INMINENTE, SOBRESTOCK, BAJA_ROTACION o nulo) y `nivel`
(producto o categoría). Códigos HTTP: 200 correcto, 422 datos inválidos, 500 error interno.

Con nivel categoría y al menos 9 semanas de `historial_categoria`, el servicio pronostica la
categoría y multiplica cada semana por la participación del producto; si falta ese historial usa
el nivel producto. Para horizontes de más de una semana el pronóstico es recursivo.

Ejemplo:

```bash
curl -s -X POST http://localhost:8000/predict -H "Content-Type: application/json" -d @solicitud.json
```

### 5.4 Reglas de negocio (rules.py)

| Regla | Fórmula |
|---|---|
| Stock de seguridad | SS = 1,65 · σ · √L (nivel de servicio del 95 %) |
| Punto de reorden | ROP = demanda semanal · L + SS |
| Cantidad sugerida | máx(0, demanda del horizonte + SS − stock − en tránsito) |
| Rotación | Alta ≥ 20 u/semana; Media ≥ 5; Baja < 5 |
| Quiebre inminente | cobertura (stock / demanda semanal) < L |
| Sobrestock | cobertura > 26 semanas |
| Baja rotación | demanda nula con stock positivo |

## 6. Datos

| Archivo | Contenido |
|---|---|
| `datos/catalogo_unificado.csv` | 177 productos: 113 del cuaderno (ZAP, ROP, BAN…) y 64 solo de las notas (V…) |
| `datos/ventas_reales_unificadas.csv` | 750 ventas reales (71 notas mayoristas y 679 pedidos minoristas), 1.308 líneas, clientes codificados |
| `ia-service/datos/ventas_reales_semanal.csv` | 164 productos × 15 semanas (10/08 a 16/11/2026), con categoría; 79 % de filas en cero |
| `datos/equivalencias_notas_cuaderno.csv` | Equivalencias entre códigos V de las notas y códigos del cuaderno |
| `datos/catalogo_ventas_2026.csv`, `ia-service/datos/ventas_2026_semanal.csv` | Primer entrenamiento (notas reales y sintéticas) |
| `*PRUEBA*` | Datos simulados para montar y probar el sistema |

`scripts/convertir_ventas_reales.py` genera los tres primeros archivos a partir de los originales
(`LEANOVA_ventas_por_unidad.xlsx` y `ventas_2026_notas_REALES.csv`), que contienen nombres de
clientes y no se publican. Las ventas anotadas por caja se convierten a unidades.

### Formato para otra empresa

Para usar el SIPD con otra empresa basta con un CSV semanal con las columnas
`sku, semana_inicio, unidades_vendidas, stock_cierre, precio_prom, categoria`, o cargar en Odoo
su catálogo (`sku, nombre, categoria, …`) y sus ventas (`fecha, nro_nota, sku, producto, cantidad,
precio_unitario, cliente, origen`) con `scripts/preparar_odoo.py`.

## 7. Reentrenamiento

```bash
./sipd.sh reentrenar [corte]      # exporta sipd.dataset.semanal de Odoo (con categoría) y entrena
```

Equivale a `scripts/exportar_dataset.py --db leanova_real --user … --password …` seguido de
`./sipd.sh entrenar datos/dataset.csv [corte]`. Se recomienda reentrenar cada trimestre y, sobre
todo, al reunir 26 y 52 semanas de historial real, revisando en la salida qué nivel elige.

## 8. Pruebas

| Tipo | Cómo se ejecuta | Resultado (30/11/2026) |
|---|---|---|
| Unitarias (UT01–UT23) | `./sipd.sh pruebas-ia` | 23 de 23 aprobadas en Docker |
| Integración IT05 | `./sipd.sh configurar-n8n` (flujo completo) | Aprobada sobre `leanova_real` |
| Rendimiento RNF01 | `./sipd.sh medir-reales` (30 llamadas HTTP) | 0,958 s promedio, 1,074 s máximo (< 5 s) |

`scripts/tiempos_predict.csv` guarda los tiempos de la última medición.

## 9. Seguridad

- Claves en `.env` (fuera del repositorio); `N8N_KEY` cifra las credenciales de n8n.
- Odoo se consume con el usuario técnico y una clave de API que vence en 90 días.
- Los archivos con nombres de clientes están excluidos en `.gitignore`.
- En producción conviene quitar el puerto 8000 publicado y exponer Odoo y n8n detrás de HTTPS.

## 10. Respaldo y restauración

```bash
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -Fc leanova_real' > respaldo_leanova_real.dump
docker compose exec -T db sh -c 'pg_restore -U "$POSTGRES_USER" -d leanova_real --clean' < respaldo_leanova_real.dump
```

Guarda también `ia-service/models/`, el archivo `.env` y la carpeta de archivos adjuntos de Odoo (volumen `odoo-data`). La restauración completa corresponde a la prueba PN07.
