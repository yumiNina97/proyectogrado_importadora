# Manual de usuario del SIPD

Este manual es para quienes usan el sistema en la empresa: el **administrador o responsable de
compras**, que consulta predicciones y alertas, y el **personal de ventas y almacén**, que registra
las ventas en Odoo. No hace falta saber de inteligencia artificial. La instalación está en el
[Manual de instalación](manual_instalacion.md).

## 1. Qué hace el sistema

Cada lunes a las 02:00, n8n toma las ventas registradas en Odoo, las resume por producto y semana,
pide al servicio de IA la demanda de las próximas 4 semanas y guarda en Odoo:

- la **demanda estimada** de cada producto,
- su **rotación** (Alta, Media o Baja),
- la **cantidad sugerida** de reabastecimiento,
- las **alertas** de quiebre de stock, sobrestock y baja rotación, que además llegan por correo.

El sistema apoya la decisión de compra; la orden de compra al proveedor la sigue emitiendo el
administrador.

## 2. Entrar al sistema

1. Abre http://localhost:8069 (o la dirección del servidor de la empresa).
2. Escribe tu correo y contraseña. Si aparece una lista de bases, elige **leanova_real**.
3. Las funciones del sistema están en el menú **SIPD**, que solo ve el administrador.

### Usuarios y permisos por rol

| Usuario | Qué hace | Qué no puede hacer |
|---|---|---|
| Administrador / responsable de compras | Todo: predicciones, alertas, configuración y decisión de compra | — |
| Vendedora (Ventas: Usuario) | Registra y confirma sus ventas | Validar entregas, ajustar inventario, ver SIPD |
| Encargado de almacén (Inventario: Usuario) | Valida entregas y ajusta existencias; consulta las ventas | Crear o modificar ventas, ver SIPD |
| Integración n8n (usuario técnico) | Lee ventas y existencias y escribe en SIPD | Iniciar sesión |

Las reglas que impiden validar entregas sin ser de almacén y modificar ventas desde almacén están en
el módulo SIPD desde la versión 19.0.1.2.0. Las ventas se agrupan en dos equipos: **Ventas
mayoristas** (notas NV-) y **Ventas en ferias y redes** (pedidos PED-).

## 3. Registrar las ventas (personal de ventas y almacén)

La calidad de las predicciones depende de que todas las ventas estén en Odoo.

1. **Ventas → Pedidos → Nuevo**.
2. Elige el cliente (o crea uno; puede ser un código como *CLI-001*), la fecha y agrega cada
   producto con su cantidad y precio.
3. Pulsa **Confirmar**. Solo los pedidos confirmados cuentan como venta.
4. La salida del producto la valida el **encargado de almacén** en **Inventario → Entregas →
   Validar**; la vendedora no puede validarla.
5. Registra también las ventas de feria y las del cuaderno; si una venta se anula, cancela el
   pedido en lugar de borrarlo.

Recomendaciones:

- Usa siempre el producto correcto del catálogo; no escribas productos nuevos en la descripción.
- Si se vende por caja o docena, registra la cantidad en **unidades**.
- Registra las existencias reales en **Inventario → Productos → Actualizar cantidad**: sin stock
  cargado, todas las alertas salen como quiebre inminente.

## 4. Menú SIPD

| Menú | Para qué sirve |
|---|---|
| **Panel de control** | Gráfico de productos por rotación y tabla dinámica de predicciones |
| **Predicción por producto** | Demanda estimada, rotación, stock y cantidad sugerida de cada producto |
| **Alertas y recomendaciones** | Productos que requieren atención, con su severidad y estado |
| **Datos → Dataset semanal** | Ventas por producto y semana (gráfico, lista y tabla dinámica) |
| **Datos → Historial de modelos** | Versiones del modelo y sus errores (MAE, RMSE, MAPE) |
| **Datos → Ejecuciones de flujos** | Cada ejecución de n8n: fecha, estado y registros procesados |

En las vistas de lista y gráfico puedes filtrar, agrupar (por ejemplo por **Categoría**) y
exportar a Excel con **⚙ → Exportar**.

## 5. Leer una predicción

| Campo | Significado |
|---|---|
| Primera semana estimada | Lunes de la primera semana pronosticada |
| Demanda por semana | Unidades estimadas para cada una de las 4 semanas |
| Demanda estimada (horizonte) | Suma de las 4 semanas |
| Stock actual | Existencias en Odoo al momento de la predicción |
| Rotación | **Alta**: 20 o más unidades por semana; **Media**: de 5 a 19; **Baja**: menos de 5 |
| Cantidad sugerida | Lo que conviene pedir: demanda del horizonte + stock de seguridad − stock actual (nunca negativa) |
| Alerta | Ver el punto 6 |

Ejemplo real (30/11/2026): para **ZAP-10** el sistema estimó 15,8 / 2,85 / 3,92 / 5,39 unidades
en las próximas 4 semanas, rotación Media, cantidad sugerida 56,5 unidades y alerta de quiebre
inminente (la base no tiene existencias cargadas).

**Pronóstico por categoría.** Con el historial actual (15 semanas) el sistema pronostica cuánto se
venderá de cada categoría y lo reparte entre sus productos según lo que vendió cada uno en las
últimas 8 semanas. Por eso la cifra por producto es **orientativa**: úsala para decidir cuánto
comprar de cada familia de productos y ajusta el reparto con tu conocimiento del mercado. Cuando
Odoo acumule más semanas de ventas, el sistema pasará solo al pronóstico por producto si este
resulta más preciso.

## 6. Alertas

| Alerta | Cuándo aparece | Severidad | Qué hacer |
|---|---|---|---|
| **Quiebre inminente** | El stock cubre menos semanas que el tiempo de reposición (6 semanas) | Alta | Preparar la orden de compra con la cantidad sugerida |
| **Sobrestock** | El stock cubre más de 26 semanas de demanda | Media | No volver a pedir; considerar promociones |
| **Baja rotación** | Hay stock pero no se espera demanda | Baja | Revisar precio, exhibición o liquidación |

Al revisar una alerta, cambia su **Estado** de *Pendiente* a *Revisada*. Las alertas también llegan
por correo al responsable de compras cuando está configurado el SMTP.

## 7. Errores del modelo

En **Datos → Historial de modelos** cada versión muestra:

- **MAE**: cuántas unidades se equivoca en promedio por producto y semana.
- **RMSE**: parecido al MAE, pero castiga más los errores grandes.
- **MAPE**: error en porcentaje; con productos que venden pocas unidades suele ser alto, por eso
  conviene mirar sobre todo el MAE y el RMSE.

El modelo vigente aparece marcado como **Vigente**.

## 8. Ejecutar la actualización sin esperar al lunes

1. Abre http://localhost:5678 e inicia sesión en n8n.
2. Abre el flujo **SIPD WF-01 a WF-03** y pulsa **Execute workflow**.
3. En Odoo, **SIPD → Datos → Ejecuciones de flujos** debe aparecer una ejecución *Correcto*.

Si aparece *Error*, el mensaje indica en qué paso falló; también llega un correo del flujo WF-04.

## 9. Rutina semanal sugerida

1. Durante la semana: registrar todas las ventas y movimientos en Odoo.
2. Lunes: revisar **Alertas y recomendaciones**, empezando por las de severidad alta.
3. Revisar la **Predicción por producto** de los productos a pedir y decidir la compra.
4. Marcar las alertas como *Revisadas*.
5. Cada trimestre, pedir el reentrenamiento del modelo (ver el Manual técnico).

## 10. Preguntas frecuentes

**¿Por qué un producto no tiene predicción?** Necesita al menos 9 semanas de historial en el
dataset semanal.

**¿Por qué todas las alertas son de quiebre?** La base no tiene existencias registradas; carga el
stock real en Inventario.

**¿Puedo confiar en la cantidad sugerida?** Es un apoyo: combina la demanda estimada con un stock
de seguridad del 95 %. Con 15 semanas de historial el error todavía es alto, así que contrástala
con tu experiencia.
