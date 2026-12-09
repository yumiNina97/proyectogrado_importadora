# Manual de instalación del SIPD

Sistema Integrado de Predicción de Demanda y Apoyo a la Gestión de Inventario (SIPD).
Este manual explica cómo instalar el sistema en Windows o en macOS, cargar las ventas y dejarlo
funcionando. Para el uso diario consulta el [Manual de usuario](manual_usuario.md); para el detalle
de cada componente, el [Manual técnico](manual_tecnico.md).

## 1. Qué se instala

Docker ejecuta cuatro contenedores en el mismo equipo:

| Contenedor | Función | Dirección |
|---|---|---|
| `db` | PostgreSQL 16: bases de Odoo y de n8n | interna |
| `odoo` | Odoo 19 Community con Ventas, Inventario y el módulo SIPD | http://localhost:8069 |
| `n8n` | Flujos automáticos WF-01 a WF-04 | http://localhost:5678 |
| `ia-service` | Servicio de IA en FastAPI (pronóstico y reglas) | http://localhost:8000/docs |

Python se usa solo en el equipo, para los scripts que cargan el catálogo y las ventas en Odoo.

## 2. Requisitos

| Componente | Windows | macOS |
|---|---|---|
| Sistema operativo | Windows 10 u 11 de 64 bits, con la virtualización habilitada en la BIOS | Una de las tres versiones más recientes de macOS (Intel o Apple silicon) |
| Docker | Docker Desktop para Windows con WSL 2 | Docker Desktop para Mac, versión del procesador |
| Python | 3.10 o superior de python.org, marcando «Add Python to PATH» (comando `py`) | 3.10 o superior de python.org (comando `python3`) |
| Git | Git for Windows (incluye Git Bash) | Viene con las herramientas de Xcode (`xcode-select --install`) |
| Memoria y disco | 8 GB de RAM (4 GB asignados a Docker) y 15 GB libres | Igual |
| Consola | PowerShell y Git Bash | Terminal |

## 3. Obtener el proyecto

```bash
git clone https://github.com/yumiNina97/proyectogrado_importadora.git sipd
cd sipd
```

En Windows conviene una ruta corta, por ejemplo `C:\SIPD`. También se puede descargar el ZIP desde
la página del repositorio (botón **Code → Download ZIP**) y descomprimirlo.

## 4. Configurar el archivo `.env`

Copia la plantilla y edítala:

```bash
cp .env.example .env          # Windows (PowerShell): Copy-Item .env.example .env
```

| Variable | Qué poner |
|---|---|
| `DB_USER`, `DB_PASSWORD` | Usuario y contraseña de PostgreSQL. Cambia la contraseña. |
| `N8N_KEY` | Una frase larga cualquiera; n8n cifra sus credenciales con ella. No la cambies después. |
| `ODOO_DB` | Base de Odoo que usará n8n: `leanova_real` (ventas reales). |
| `ODOO_API_KEY` | Déjalo vacío: lo completa `configurar-n8n` (paso 8). |
| `SIPD_DESDE` | Fecha desde la que n8n extrae ventas, por ejemplo `2026-07-01`. |
| `SIPD_LEAD_TIME` | Tiempo de reposición de la importación, en semanas (6 por defecto). |
| `SIPD_EMAIL_ORIGEN`, `SIPD_EMAIL_DESTINO` | Correo que envía las alertas y correo de quien las recibe. |

El archivo `.env` contiene claves: no se sube al repositorio (está en `.gitignore`).

## 5. Instalación en macOS

1. Instala Docker Desktop, ábrelo y espera a que diga **Engine running**. En
   *Settings → Resources* asigna al menos 4 GB de memoria.
2. Instala Python 3 desde python.org.
3. En la Terminal, dentro de la carpeta `sipd`:

```bash
chmod +x sipd.sh
./sipd.sh revisar            # comprueba Docker, Python y archivos
./sipd.sh iniciar            # construye y levanta los 4 contenedores (la primera vez tarda)
./sipd.sh cargar-reales      # crea la base leanova_real: 177 productos y 750 ventas reales
./sipd.sh entrenar-reales    # entrena la IA con las ventas reales (corte 2026-11-02)
./sipd.sh configurar-n8n     # usuario técnico, clave de API, flujos y primera ejecución
./sipd.sh pruebas-ia         # 23 pruebas unitarias
./sipd.sh medir-reales       # tiempo de respuesta de /predict (requisito RNF01)
```

`cargar-reales` pide tu correo y una contraseña: serán el usuario administrador de Odoo.
`./sipd.sh` sin argumentos muestra todos los atajos.

## 6. Instalación en Windows

1. En PowerShell como administrador: `wsl --install`; reinicia el equipo.
2. Instala Docker Desktop, ábrelo y espera **Engine running**; asigna al menos 4 GB de memoria.
3. Instala Python (marcando «Add Python to PATH») y Git for Windows.
4. Clona el proyecto en `C:\SIPD`. El archivo `.gitattributes` del repositorio mantiene los
   scripts `.sh` con fin de línea LF; si editas `init-db.sh`, guárdalo con LF, porque con CRLF
   PostgreSQL no puede crear la base de n8n.
5. En PowerShell, dentro de `C:\SIPD`:

| Paso | Comando (PowerShell) |
|---|---|
| Levantar los contenedores | `docker compose up -d --build` |
| Crear el entorno de Python | `py -m venv .venv` y `.venv\Scripts\pip install openpyxl` |
| Cargar las ventas reales en Odoo | `.venv\Scripts\python scripts\preparar_odoo.py --db leanova_real --catalogo ../datos/catalogo_unificado.csv --stock ninguno --ventas ../datos/ventas_reales_unificadas.csv` |
| Entrenar la IA | `docker compose run --rm ia-service python train.py datos/ventas_reales_semanal.csv 2026-11-02` y luego `docker compose restart ia-service` |
| Pruebas unitarias | `docker compose run --rm ia-service sh -c "pip install -q pytest && python -m pytest -v tests"` |
| Medir /predict | `cd scripts` y `..\.venv\Scripts\python medir_predict.py --archivo ..\ia-service\datos\ventas_reales_semanal.csv --sku ZAP-10 --veces 30` |
| Detener | `docker compose down` |

6. Para configurar n8n abre **Git Bash** en `C:\SIPD` y ejecuta `bash scripts/configurar_n8n.sh`.
   Si Git Bash no encuentra `python3`, crea el alias con `alias python3=py` antes del comando, o
   sigue la configuración manual del punto 8.2.

## 7. Comprobar que todo funciona

| Qué abrir | Qué debe verse |
|---|---|
| http://localhost:8069 | Inicio de sesión de Odoo; con tu correo entras a la base `leanova_real` y ves el menú **SIPD** |
| http://localhost:5678 | n8n con los flujos *SIPD WF-01 a WF-03* y *SIPD WF-04* |
| http://localhost:8000/health | `"estado": "ok"` y `"nivel": "categoria"` |
| http://localhost:8000/docs | Documentación interactiva del servicio de IA |

En Odoo, **SIPD → Datos → Ejecuciones de flujos** debe mostrar la ejecución de `configurar-n8n`
con estado *Correcto*.

## 8. Configuración de n8n

### 8.1 Automática

`./sipd.sh configurar-n8n` (o `bash scripts/configurar_n8n.sh` en Git Bash) hace lo siguiente:

1. Crea en Odoo el usuario técnico `n8n@leanova.local` con permisos mínimos y una clave de API
   que vence en 90 días.
2. Guarda la clave en `.env` (`ODOO_API_KEY`) y reinicia n8n.
3. Importa los flujos WF-04 (control de errores) y WF-01 a WF-03 (actualización semanal).
4. Ejecuta el flujo una vez.

Vuelve a ejecutarlo cuando cambies `ODOO_DB` o cuando venza la clave.

### 8.2 Manual (si el script no se puede usar)

1. En Odoo, entra con tu usuario → *Ajustes → Usuarios* → crea el usuario `n8n@leanova.local`
   con los grupos *Ventas: todos los documentos*, *Inventario: usuario* y *SIPD: administrador*.
2. Inicia sesión como ese usuario (o usa *Cambiar a este usuario*), ve a *Mis preferencias →
   Seguridad de la cuenta → Nueva clave de API* y copia la clave en `ODOO_API_KEY` de `.env`.
3. Ejecuta `docker compose up -d n8n` para que n8n lea la clave.
4. En n8n: *Create workflow → ⋯ → Import from file* y elige primero
   `n8n/SIPD_WF04_control_de_errores.json` y luego `n8n/SIPD_WF01-03_actualizacion_semanal.json`.
5. En el flujo WF-01 a WF-03, *Settings → Error workflow* = SIPD WF-04. Actívalo con el
   interruptor **Active** y pulsa **Execute workflow** para probarlo.

### 8.3 Correo de alertas (SMTP)

Los nodos *WF-03 Enviar alertas* y *WF-04 Avisar al administrador* necesitan una credencial SMTP:

1. En n8n: *Credentials → Add credential → SMTP*.
2. Con Gmail: host `smtp.gmail.com`, puerto `465`, SSL activado, usuario = tu correo y como
   contraseña una **contraseña de aplicación** (Cuenta de Google → Seguridad → Verificación en dos
   pasos → Contraseñas de aplicaciones).
3. Asigna la credencial a los dos nodos de correo y guarda los flujos.

Mientras no exista la credencial, los flujos siguen funcionando y solo omiten el correo.

## 9. Volver a entrenar y actualizar

| Situación | Qué hacer |
|---|---|
| Pasaron varias semanas con ventas nuevas en Odoo | Ejecutar el flujo (se actualiza el dataset) y luego `./sipd.sh entrenar <csv> <corte>` con el dataset exportado (`scripts/exportar_dataset.py`) |
| Se actualizó el código del módulo SIPD | `./sipd.sh actualizar-modulo leanova_real` |
| Aplicar el logo y los colores de LEANOVA Import (módulo `leanova_tema`) | `./sipd.sh instalar-tema leanova_real` (y `leanova_demo` si se usa) |
| Se actualizó el código del servicio de IA | `./sipd.sh iniciar` (reconstruye la imagen) |
| Llegan nuevas notas o páginas del cuaderno | Agregarlas a los archivos originales y ejecutar `./sipd.sh convertir-reales` y `./sipd.sh cargar-reales` (las ventas ya cargadas no se duplican) |
| Bajar la última versión del repositorio | `git pull` y luego `./sipd.sh iniciar` |

## 10. Bases de datos de Odoo

| Base | Contenido | Uso |
|---|---|---|
| `leanova_real` | 177 productos y 750 ventas reales (notas mayoristas y cuaderno minorista) | Base de trabajo |
| `leanova` | 141 productos de las notas y 297 notas (71 reales y 226 sintéticas) | Primer entrenamiento |
| `leanova_prueba` | Datos simulados (`*PRUEBA*`) | Ensayos (`./sipd.sh preparar-odoo`) |
| `leanova_demo` | Las mismas ventas reales y un stock demostrativo | Probar las alertas de sobrestock y baja rotación, y los permisos por rol |

Odoo arranca con `--db-filter=^leanova`, por lo que solo muestra estas bases y nunca la de n8n.

## 11. Problemas frecuentes

| Síntoma | Causa y solución |
|---|---|
| Odoo responde error 500 `KeyError: ir.http` | La base de n8n se creó con el usuario de Odoo (configuración anterior). `docker compose down -v` y `./sipd.sh iniciar` (borra los datos). |
| `configurar-n8n` muestra `port 5679 is already in use` | Versión anterior del script; la actual ejecuta el flujo en el puerto 5681. Actualiza con `git pull`. |
| `configurar-n8n` dice `Base de Odoo: leanova` | `.env` sigue con `ODOO_DB=leanova`; cámbialo a `leanova_real` y repite. |
| `permission denied` al ejecutar `sipd.sh` (macOS) | `chmod +x sipd.sh` |
| `docker` no se reconoce (Windows) | Docker Desktop no está abierto o falta WSL 2. |
| La carga de ventas se corta | Repite el mismo comando: las ventas ya cargadas se omiten. |
| `/health` responde *modelo no entrenado* | Ejecuta `./sipd.sh entrenar-reales`. |
| El Mac entra en reposo durante la carga | `sipd.sh` usa `caffeinate`; en Windows desactiva la suspensión mientras carga. |

Para ver los registros de un contenedor: `./sipd.sh logs odoo` (o `n8n`, `ia-service`, `db`).
