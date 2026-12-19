#!/usr/bin/env python3
"""
Guarda en GitHub los 4 secretos que necesita la automatización de insignias,
sin mostrarlos en pantalla ni pasarlos por el chat:

  BADGE_PRIVATE_KEY     tu llave privada (de llave_privada.key)
  GMAIL_CLIENT_ID       del cliente OAuth "App de escritorio" de Google Cloud
  GMAIL_CLIENT_SECRET   (puedes reusar el mismo client_secret*.json del subidor de YouTube)
  GMAIL_REFRESH_TOKEN   permiso para leer los avisos de Vaki y mandar las insignias

Se corre UNA vez, en tu Mac, desde la carpeta insignias-verificables:
    python3 scripts/configurar_secretos.py

Necesitas: gh instalado y con sesión (brew install gh && gh auth login),
y la API de Gmail activada en tu proyecto de Google Cloud. No necesita librerías extra.
"""
import glob
import http.server
import json
import os
import secrets
import shutil
import subprocess
import sys
import threading
import urllib.parse
import urllib.request
import webbrowser

REPO = "RewardGuard/insignias"
SCOPE = "https://www.googleapis.com/auth/gmail.modify"  # leer avisos, poner etiquetas y enviar
AQUI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def gh_set(nombre: str, valor: str):
    r = subprocess.run(["gh", "secret", "set", nombre, "--repo", REPO], input=valor, text=True,
                       capture_output=True)
    print(("  ✓ " if r.returncode == 0 else "  ✗ ") + nombre + ("" if r.returncode == 0 else f": {r.stderr.strip()}"))
    return r.returncode == 0


def buscar_cliente():
    if len(sys.argv) > 1:
        return sys.argv[1]
    cands = []
    for d in (os.getcwd(), os.path.expanduser("~/Downloads"), os.path.expanduser("~/Descargas")):
        cands += glob.glob(os.path.join(d, "client_secret*.json"))
    return max(cands, key=os.path.getmtime) if cands else None


def oauth(cliente: dict) -> str:
    codigo = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            codigo.update({k: v[0] for k, v in q.items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write("Listo. Ya puedes cerrar esta pestaña y volver a la terminal.".encode())

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    redirect = f"http://127.0.0.1:{srv.server_port}/"
    estado = secrets.token_urlsafe(16)
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
        "client_id": cliente["client_id"], "redirect_uri": redirect, "response_type": "code",
        "scope": SCOPE, "access_type": "offline", "prompt": "consent", "state": estado,
    })
    t = threading.Thread(target=srv.handle_request)
    t.start()
    print("\nSe va a abrir tu navegador. Entra con la cuenta de Gmail que recibe los avisos de Vaki")
    print("(la cuenta de Gmail que envía las insignias) y acepta. Si sale 'Google no verificó esta app': Avanzado → Ir a ...")
    print(f"Si no se abre, copia este link:\n{url}\n")
    webbrowser.open(url)
    t.join()
    if codigo.get("state") != estado or "code" not in codigo:
        sys.exit(f"No se autorizó: {codigo.get('error', 'sin código')}")
    datos = urllib.parse.urlencode({
        "code": codigo["code"], "client_id": cliente["client_id"], "client_secret": cliente["client_secret"],
        "redirect_uri": redirect, "grant_type": "authorization_code",
    }).encode()
    with urllib.request.urlopen("https://oauth2.googleapis.com/token", datos, timeout=30) as r:
        tok = json.load(r)
    if "refresh_token" not in tok:
        sys.exit("Google no devolvió refresh_token. Vuelve a correr el script.")
    return tok["refresh_token"]


def main():
    if not shutil.which("gh") or subprocess.run(["gh", "auth", "status"], capture_output=True).returncode != 0:
        sys.exit("Necesitas gh con sesión iniciada: brew install gh  y luego  gh auth login")

    llave = os.path.join(AQUI, "llave_privada.key")
    if not os.path.exists(llave):
        sys.exit("No encontré llave_privada.key. Corre esto desde tu carpeta insignias-verificables.")
    print("1) Llave de firma")
    with open(llave, encoding="utf-8") as f:
        gh_set("BADGE_PRIVATE_KEY", f.read().strip())

    print("\n2) Gmail")
    ruta = buscar_cliente()
    if not ruta:
        print("No encontré client_secret*.json en esta carpeta ni en Descargas.")
        print("Usa el mismo del subidor de YouTube, o descarga uno de tipo 'App de escritorio' en")
        print("https://console.cloud.google.com/auth/clients")
        print("Activa también la API de Gmail: https://console.cloud.google.com/apis/library/gmail.googleapis.com")
        sys.exit(1)
    with open(ruta, encoding="utf-8") as f:
        cliente = json.load(f).get("installed")
    if not cliente:
        sys.exit("Ese client_secret no es de tipo 'App de escritorio'.")
    refresh = oauth(cliente)
    ok = all([gh_set("GMAIL_CLIENT_ID", cliente["client_id"]),
              gh_set("GMAIL_CLIENT_SECRET", cliente["client_secret"]),
              gh_set("GMAIL_REFRESH_TOKEN", refresh)])
    print("\nTodo listo. La automatización ya puede correr." if ok else "\nAlgo falló; revisa los mensajes de arriba.")


if __name__ == "__main__":
    main()
