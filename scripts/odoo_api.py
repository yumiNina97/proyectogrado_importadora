"""Conexión mínima a Odoo por JSON-RPC (sin librerías externas). Probado contra la API de Odoo 17-19."""
import json
import urllib.request


class Odoo:
    def __init__(self, url, db, user, password):
        self.url, self.db, self.password = url.rstrip("/"), db, password
        self.uid = self._call("common", "login", db, user, password)
        if not self.uid:
            raise SystemExit("No se pudo iniciar sesión: revisa --db, --user y --password.")
        self.version = self._call("common", "version")["server_version_info"][0]

    def _call(self, service, method, *args):
        body = json.dumps({"jsonrpc": "2.0", "method": "call",
                           "params": {"service": service, "method": method, "args": args}}).encode()
        req = urllib.request.Request(self.url + "/jsonrpc", body, {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=300) as r:
            res = json.loads(r.read())
        if res.get("error"):
            err = res["error"].get("data", {}).get("message") or res["error"].get("message")
            raise RuntimeError(f"Odoo respondió con error: {err}")
        return res.get("result")

    def call(self, model, method, *args, **kwargs):
        return self._call("object", "execute_kw", self.db, self.uid, self.password, model, method, list(args), kwargs)

    def search_read(self, model, domain, fields, **kw):
        return self.call(model, "search_read", domain, fields=fields, **kw)


def argumentos(parser):
    parser.add_argument("--url", default="http://localhost:8069")
    parser.add_argument("--db", required=True, help="nombre de la base de datos, ej. leanova")
    parser.add_argument("--user", required=True, help="correo del administrador")
    parser.add_argument("--password", required=True)
    return parser
