"""Prepara Odoo de una sola vez: crea la base, instala el módulo SIPD, te da acceso
al menú SIPD y carga el catálogo, el stock y las ventas de PRUEBA.

Uso (desde la carpeta sipd, con Odoo ya encendido):
  ./sipd.sh preparar-odoo
o directamente:
  .venv/bin/python scripts/preparar_odoo.py --user tu@correo.com

Pide la contraseña sin mostrarla. Se puede volver a ejecutar: lo que ya existe se reutiliza
(la base, el módulo, los productos y las notas ya cargadas).
"""
import argparse
import getpass
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
from odoo_api import Odoo  # noqa: E402


def rpc(url, service, method, *args, timeout=60):
    body = json.dumps({"jsonrpc": "2.0", "method": "call",
                       "params": {"service": service, "method": method, "args": list(args)}}).encode()
    req = urllib.request.Request(url.rstrip("/") + "/jsonrpc", body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        res = json.loads(r.read())
    if res.get("error"):
        err = res["error"].get("data", {}).get("message") or res["error"].get("message")
        raise RuntimeError(err)
    return res.get("result")


def esperar_odoo(url, minutos=10):
    print("1) Esperando a que Odoo responda", end="", flush=True)
    fin = time.time() + minutos * 60
    errores_500 = 0
    while time.time() < fin:
        try:
            bases = rpc(url, "db", "list", timeout=10)
            print(" ✓")
            return bases
        except urllib.error.HTTPError as e:
            errores_500 += 1
            if errores_500 >= 3:
                raise SystemExit(f"\nOdoo está encendido pero responde con error {e.code}. "
                                 "Mira ./sipd.sh logs odoo y copia el mensaje.")
            print("!", end="", flush=True)
            time.sleep(5)
        except (urllib.error.URLError, ConnectionError, TimeoutError, RuntimeError, OSError):
            print(".", end="", flush=True)
            time.sleep(5)
    raise SystemExit("\nOdoo no respondió. ¿Ejecutaste ./sipd.sh iniciar? Mira ./sipd.sh logs odoo")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--url", default="http://localhost:8069")
    p.add_argument("--db", default="leanova_prueba")
    p.add_argument("--user", help="tu correo: será el usuario administrador de Odoo")
    p.add_argument("--password", help="si no lo pones, se pide sin mostrarlo")
    p.add_argument("--master", default="admin", help="contraseña maestra de Odoo (por defecto 'admin' en una instalación nueva)")
    p.add_argument("--limite", type=int, default=0, help="cargar solo N notas de venta (0 = todas)")
    p.add_argument("--sin-ventas", action="store_true", help="no cargar las notas de venta")
    p.add_argument("--catalogo", default="../datos/catalogo_limpio.csv", help="CSV del catálogo (relativo a scripts/)")
    p.add_argument("--stock", default="../datos/stock_actual_PRUEBA.csv", help="CSV de existencias; 'ninguno' para no cargar")
    p.add_argument("--ventas", default="../datos/ventas_PRUEBA_notas.csv", help="CSV o XLSX de notas de venta")
    a = p.parse_args()
    a.user = a.user or input("Tu correo (usuario de Odoo): ").strip()
    a.password = a.password or getpass.getpass("Contraseña para Odoo (no se muestra): ")

    bases = esperar_odoo(a.url)

    if a.db in bases:
        print(f"2) La base '{a.db}' ya existe ✓")
    else:
        print(f"2) Creando la base '{a.db}' en español, Bolivia, sin datos demo (1-3 min)...")
        rpc(a.url, "db", "create_database", a.master, a.db, False, "es_419", a.password, a.user, "bo", "",
            timeout=900)
        print("   ✓ base creada")

    odoo = Odoo(a.url, a.db, a.user, a.password)
    print(f"   Conectado a Odoo {odoo.version} como {a.user}")

    mod = odoo.search_read("ir.module.module", [("name", "=", "sipd")], ["state"])
    if not mod:
        print("3) Actualizando la lista de aplicaciones...")
        odoo.call("ir.module.module", "update_list")
        mod = odoo.search_read("ir.module.module", [("name", "=", "sipd")], ["state"])
    if not mod:
        raise SystemExit("No encuentro el módulo SIPD: revisa que exista la carpeta addons/sipd "
                         "y ejecuta 'docker compose restart odoo'.")
    if mod[0]["state"] != "installed":
        print("3) Instalando el módulo SIPD (y Ventas e Inventario). Tarda 1-3 min...")
        odoo.call("ir.module.module", "button_immediate_install", [mod[0]["id"]])
        print("   ✓ módulo SIPD instalado")
    else:
        print("3) El módulo SIPD ya está instalado ✓")

    grupo = odoo.search_read("ir.model.data", [("module", "=", "sipd"), ("name", "=", "group_sipd_admin")], ["res_id"])
    campos = odoo.call("res.users", "fields_get", attributes=["type"])
    campo = "group_ids" if "group_ids" in campos else "groups_id"
    odoo.call("res.users", "write", [odoo.uid], {campo: [(4, grupo[0]["res_id"])]})
    print("4) Tu usuario ya ve el menú SIPD ✓")

    py = sys.executable
    comun = ["--url", a.url, "--db", a.db, "--user", a.user, "--password", a.password]
    print(f"5) Cargando catálogo ({os.path.basename(a.catalogo)})" + ("" if a.stock == "ninguno" else " y existencias") + "...")
    extra_stock = [] if a.stock == "ninguno" else ["--stock", a.stock]
    subprocess.run([py, "cargar_catalogo.py", *comun, "--catalogo", a.catalogo, *extra_stock], cwd=AQUI, check=True)
    if not a.sin_ventas:
        print(f"6) Cargando las notas de venta ({os.path.basename(a.ventas)}); si se corta, vuelve a ejecutar y continúa...")
        extra = ["--limite", str(a.limite)] if a.limite else []
        subprocess.run([py, "cargar_ventas.py", *comun, "--archivo", a.ventas, *extra],
                       cwd=AQUI, check=True)

    n_prod = odoo.call("product.template", "search_count", [("default_code", "!=", False)])
    n_ped = odoo.call("sale.order", "search_count", [("client_order_ref", "!=", False)])
    print(f"\nLISTO. En '{a.db}': {n_prod} productos y {n_ped} pedidos de venta cargados.")
    print("Abre http://localhost:8069 y entra con tu correo y contraseña.")


if __name__ == "__main__":
    main()
