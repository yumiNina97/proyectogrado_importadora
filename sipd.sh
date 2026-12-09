#!/bin/bash
# Atajos del SIPD para macOS.  Uso:  ./sipd.sh <comando>
# Ejecutar siempre desde la carpeta sipd (la que tiene docker-compose.yml).
cd "$(dirname "$0")" || exit 1

ayuda() {
cat <<'TXT'
Comandos:
  ./sipd.sh revisar           Comprueba que Docker, Python y los archivos estén listos
  ./sipd.sh iniciar           Construye y levanta PostgreSQL, Odoo, n8n y el servicio de IA
  ./sipd.sh estado            Muestra los contenedores y la respuesta de /health
  ./sipd.sh logs [servicio]   Muestra los errores (odoo, n8n, ia-service, db)
  ./sipd.sh preparar-python   Crea el entorno .venv para los scripts de carga (una sola vez)
  ./sipd.sh preparar-odoo     Crea la base leanova_prueba, instala SIPD y carga catálogo, stock y ventas de PRUEBA
  ./sipd.sh configurar-n8n    Crea el usuario técnico y su clave en Odoo, importa los flujos en n8n y los ejecuta
  ./sipd.sh abrir             Abre Odoo, n8n y la página de la IA en el navegador
  ./sipd.sh cargar-2026       Crea la base leanova con los 141 productos y las ventas 2026 (reales + sintéticas)
  ./sipd.sh entrenar-2026     Entrena la IA con las ventas 2026 (usa 'reales' para entrenar solo con las notas reales)
  ./sipd.sh convertir-reales  Une el cuaderno minorista y las notas mayoristas reales (catálogo y dataset semanal)
  ./sipd.sh cargar-reales     Crea la base leanova_real con el catálogo unificado y SOLO ventas reales
  ./sipd.sh entrenar-reales [corte]  Entrena con las ventas reales (por defecto corte 2026-11-02)
  ./sipd.sh actualizar-modulo [base] Actualiza el módulo SIPD en una base que ya existe (por defecto leanova_real)
  ./sipd.sh instalar-tema [base]   Instala el logo y los colores de LEANOVA Import en Odoo (por defecto leanova_real)
  ./sipd.sh pruebas-ia        Ejecuta las 23 pruebas unitarias dentro del contenedor de IA
  ./sipd.sh entrenar [csv] [corte]  Entrena y compara los modelos (por defecto los datos de PRUEBA) y reinicia la IA
  ./sipd.sh exportar-dataset  Exporta de Odoo el dataset semanal con categoría a ia-service/datos/dataset.csv
  ./sipd.sh reentrenar [corte]  Exporta el dataset de Odoo y entrena con él (para reentrenar con ventas nuevas)
  ./sipd.sh medir [sku]       Prueba RNF01: 30 llamadas a /predict (por defecto E00001, datos de PRUEBA)
  ./sipd.sh medir-reales [sku]  Igual, con las ventas reales y el pronóstico por categoría (por defecto ZAP-10)
  ./sipd.sh detener           Apaga todo (los datos se conservan)
  ./sipd.sh borrar-todo       Borra contenedores Y bases de datos (pide confirmación)
TXT
}

case "$1" in
  revisar)
    command -v docker >/dev/null && echo "✓ Docker instalado" || echo "✗ Falta Docker Desktop"
    docker info >/dev/null 2>&1 && echo "✓ Docker está encendido" || echo "✗ Abre Docker Desktop y espera 'Engine running'"
    command -v python3 >/dev/null && echo "✓ $(python3 --version)" || echo "✗ Falta Python 3"
    [ -f .env ] && echo "✓ .env existe (ODOO_DB=$(grep ^ODOO_DB= .env | cut -d= -f2))" || echo "✗ Falta .env: cp .env.example .env"
    [ -f init-db.sh ] && [ -d addons/sipd ] && [ -f ia-service/main.py ] && echo "✓ Archivos del kit completos" || echo "✗ Faltan archivos del kit"
    [ -d .venv ] && echo "✓ Entorno Python .venv listo" || echo "· Aún no creaste .venv (./sipd.sh preparar-python)"
    ;;
  iniciar)   docker compose up -d --build && docker compose ps ;;
  estado)    docker compose ps; echo; curl -s http://localhost:8000/health || echo "IA no responde todavía"; echo ;;
  logs)      docker compose logs -f --tail=100 "${2:-odoo}" ;;
  preparar-python)
    python3 -m venv .venv && .venv/bin/pip install -q --upgrade pip openpyxl && echo "✓ .venv listo (usa: source .venv/bin/activate)" ;;
  preparar-odoo)
    [ -d .venv ] || { python3 -m venv .venv && .venv/bin/pip install -q --upgrade pip openpyxl; }
    caffeinate -i .venv/bin/python scripts/preparar_odoo.py "${@:2}" ;;
  cargar-2026)
    [ -d .venv ] || { python3 -m venv .venv && .venv/bin/pip install -q --upgrade pip openpyxl; }
    caffeinate -i .venv/bin/python scripts/preparar_odoo.py --db leanova \
      --catalogo ../datos/catalogo_ventas_2026.csv --stock ninguno \
      --ventas ../datos/ventas_2026_notas.csv "${@:2}" ;;
  entrenar-2026)
    f=datos/ventas_2026_semanal.csv; [ "$2" = "reales" ] && f=datos/ventas_2026_REALES_semanal.csv
    "$0" entrenar "$f" ;;
  convertir-reales)
    [ -d .venv ] || { python3 -m venv .venv && .venv/bin/pip install -q --upgrade pip openpyxl; }
    .venv/bin/python scripts/convertir_ventas_reales.py ;;
  cargar-reales)
    [ -d .venv ] || { python3 -m venv .venv && .venv/bin/pip install -q --upgrade pip openpyxl; }
    caffeinate -i .venv/bin/python scripts/preparar_odoo.py --db leanova_real \
      --catalogo ../datos/catalogo_unificado.csv --stock ninguno \
      --ventas ../datos/ventas_reales_unificadas.csv "${@:2}" ;;
  entrenar-reales)
    "$0" entrenar datos/ventas_reales_semanal.csv "${2:-2026-11-02}" ;;
  actualizar-modulo)
    docker compose run --rm odoo odoo -d "${2:-leanova_real}" -u sipd --stop-after-init \
      && docker compose restart odoo && echo "✓ Módulo SIPD actualizado en ${2:-leanova_real}" ;;
  instalar-tema)
    docker compose run --rm odoo odoo -d "${2:-leanova_real}" -i leanova_tema --stop-after-init \
      && docker compose restart odoo && echo "✓ Logo y colores de LEANOVA instalados en ${2:-leanova_real}" ;;
  exportar-dataset)
    [ -d .venv ] || { python3 -m venv .venv && .venv/bin/pip install -q --upgrade pip openpyxl; }
    DB=$(grep '^ODOO_DB=' .env | cut -d= -f2)
    read -r -p "Tu correo (usuario de Odoo): " U; read -r -s -p "Contraseña: " C; echo
    (cd scripts && ../.venv/bin/python exportar_dataset.py --db "${DB:-leanova_real}" --user "$U" --password "$C") ;;
  reentrenar)
    "$0" exportar-dataset && "$0" entrenar datos/dataset.csv ${2:+"$2"} ;;
  medir-reales)
    cd scripts && ../.venv/bin/python medir_predict.py --archivo ../ia-service/datos/ventas_reales_semanal.csv --sku "${2:-ZAP-10}" --veces 30 ;;
  configurar-n8n) bash scripts/configurar_n8n.sh ;;
  abrir)
    open http://localhost:8069 http://localhost:5678 http://localhost:8000/docs ;;
  pruebas-ia)
    docker compose run --rm ia-service sh -c "pip install -q pytest && python -m pytest -v tests" ;;
  entrenar)
    docker compose run --rm ia-service python train.py "${2:-datos/ventas_PRUEBA_semanal.csv}" ${3:+"$3"} \
      && docker compose restart ia-service && sleep 3 && curl -s http://localhost:8000/health; echo ;;
  medir)
    cd scripts && ../.venv/bin/python medir_predict.py --archivo ../datos/ventas_PRUEBA_semanal.csv --sku "${2:-E00001}" --veces 30 ;;
  detener)   docker compose down ;;
  borrar-todo)
    read -r -p "Esto borra las bases de Odoo y n8n. Escribe SI para continuar: " r
    case "$r" in
      SI|si|Si|sI|SÍ|sí|Sí) docker compose down -v && echo "✓ Contenedores y bases borrados. Ahora: ./sipd.sh iniciar" ;;
      *) echo "No se borró nada (escribiste '$r')." ;;
    esac ;;
  *) ayuda ;;
esac
