#!/usr/bin/env python3
"""
Insignias verificables del Robot que escribe con tu letra.

Cada insignia es un pequeño JSON firmado con tu llave privada (Ed25519).
La página verificar.html comprueba la firma con tu llave pública.
Sin la llave privada nadie puede fabricar una insignia válida.

Uso:
  python emitir.py init
      Crea llave_privada.key (NO la subas nunca) y llave_publica.txt (esa sí se publica).

  python emitir.py emitir --nombre "Ana López" --nivel plata
  python emitir.py emitir --nombre "Luis" --nivel impulsor --monto 350
      Crea emitidas/<id>.png (la insignia con su QR) y te da el link para verificarla.
      Niveles: bronce, plata, oro, platino (mensuales) e impulsor (aporte único).

  python emitir.py revocar <id>
      La agrega a revocadas.json (por ejemplo si alguien cancela o hubo un error).

Requisitos: pip install "qrcode[pil]" pillow
"""
import argparse
import base64
import datetime as dt
import json
import os
import secrets
import sys

import ed25519_puro

AQUI = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(AQUI, "config.json")
PRIVADA = os.path.join(AQUI, "llave_privada.key")
PUBLICA = os.path.join(AQUI, "llave_publica.txt")
REVOCADAS = os.path.join(AQUI, "revocadas.json")
EMITIDAS = os.path.join(AQUI, "emitidas")

NIVELES = {
    # nivel: (texto, tipo, monto por defecto MXN)
    "bronce": ("Bronce", "mensual", 50),
    "plata": ("Plata", "mensual", 100),
    "oro": ("Oro", "mensual", 250),
    "platino": ("Platino", "mensual", 500),
    "impulsor": ("Impulsor", "unico", None),
}
IMAGEN_BASE = {
    "bronce": "insignia_bronce.png",
    "plata": "insignia_plata.png",
    "oro": "insignia_oro.png",
    "platino": "insignia_platino.png",
    "impulsor": "insignia_aporte_unico.png",
}


def b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def b64u_dec(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def cargar_config() -> dict:
    with open(CONFIG, encoding="utf-8") as f:
        return json.load(f)


def init(_args):
    if os.path.exists(PRIVADA):
        sys.exit("Ya existe llave_privada.key. Si la borras, las insignias ya emitidas dejan de ser válidas.")
    semilla = secrets.token_bytes(32)
    with open(PRIVADA, "w", encoding="utf-8") as f:
        f.write(b64u(semilla) + "\n")
    try:
        os.chmod(PRIVADA, 0o600)
    except OSError:
        pass
    pub = ed25519_puro.publica(semilla)
    with open(PUBLICA, "w", encoding="utf-8") as f:
        f.write(b64u(pub) + "\n")
    if not os.path.exists(REVOCADAS):
        with open(REVOCADAS, "w", encoding="utf-8") as f:
            f.write("[]\n")
    print("Listo.")
    print("  llave_privada.key  -> guárdala en un lugar seguro y NUNCA la subas a GitHub.")
    print("  llave_publica.txt  -> esta sí se publica junto con verificar.html.")


def leer_semilla() -> bytes:
    # En GitHub Actions la llave llega por el secreto BADGE_PRIVATE_KEY; en tu compu, por el archivo.
    env = os.environ.get("BADGE_PRIVATE_KEY", "").strip()
    if env:
        return b64u_dec(env)
    if not os.path.exists(PRIVADA):
        sys.exit("Primero corre: python emitir.py init")
    with open(PRIVADA, encoding="utf-8") as f:
        return b64u_dec(f.read().strip())


def firmar(datos: dict) -> str:
    semilla = leer_semilla()
    cuerpo = json.dumps(datos, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode()
    firma = ed25519_puro.firmar(semilla, cuerpo)
    with open(PUBLICA, encoding="utf-8") as f:
        if not ed25519_puro.verificar(b64u_dec(f.read().strip()), cuerpo, firma):
            sys.exit("La llave pública no corresponde a la privada. Revisa llave_publica.txt.")
    return b64u(cuerpo) + "." + b64u(firma)


def dibujar(nivel: str, datos: dict, url: str, salida: str):
    import qrcode
    from PIL import Image, ImageDraw, ImageFont

    fuente_b = fuente_r = None
    for b, r in [("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
                 ("C:/Windows/Fonts/arialbd.ttf", "C:/Windows/Fonts/arial.ttf"),
                 ("/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf")]:
        if os.path.exists(b) and os.path.exists(r):
            fuente_b, fuente_r = b, r
            break

    def fnt(path, size):
        return ImageFont.truetype(path, size) if path else ImageFont.load_default()

    W, H = 1200, 900
    im = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(im)
    base = Image.open(os.path.join(AQUI, "insignias", IMAGEN_BASE[nivel])).convert("RGBA").resize((560, 560))
    im.paste(base, (40, 120), base)

    qr = qrcode.QRCode(border=2, box_size=8)
    qr.add_data(url)
    qr.make(fit=True)
    q = qr.make_image(fill_color="black", back_color="white").convert("RGB").resize((380, 380))
    im.paste(q, (700, 170))

    d.text((40, 40), datos["proyecto"], font=fnt(fuente_b, 40), fill="#111")
    d.text((700, 560), "Escanea para verificar", font=fnt(fuente_r, 28), fill="#444")
    monto = f"${datos['monto']:,} MXN" + (" al mes" if datos["tipo"] == "mensual" else " (aporte único)")
    lineas = [
        (f"Otorgada a: {datos['nombre']}", fnt(fuente_b, 36)),
        (f"Insignia {datos['nivel']} · {monto}", fnt(fuente_r, 30)),
        (f"Emitida el {datos['fecha']} · ID {datos['id']}", fnt(fuente_r, 24)),
    ]
    y = 710
    for t, f in lineas:
        d.text((40, y), t, font=f, fill="#222")
        y += 50
    im.save(salida)


def crear(nombre: str, nivel: str, monto=None, fecha=None, guardar_registro=True):
    """Firma y dibuja una insignia. Devuelve (datos, url, ruta_png)."""
    cfg = cargar_config()
    nivel = nivel.lower()
    if nivel not in NIVELES:
        raise ValueError(f"Nivel desconocido. Usa uno de: {', '.join(NIVELES)}")
    texto, tipo, monto_def = NIVELES[nivel]
    monto = monto if monto not in (None, "", 0) else monto_def
    if monto is None or int(monto) <= 0:
        raise ValueError("Para un aporte único indica el monto")
    datos = {
        "v": 1,
        "id": secrets.token_hex(4),
        "nombre": nombre.strip(),
        "nivel": texto,
        "tipo": tipo,
        "monto": int(monto),
        "moneda": "MXN",
        "fecha": fecha or dt.date.today().isoformat(),
        "proyecto": cfg["proyecto"],
        "emisor": cfg["emisor"],
    }
    token = firmar(datos)
    url = cfg["url_verificar"] + "#" + token
    os.makedirs(EMITIDAS, exist_ok=True)
    salida = os.path.join(EMITIDAS, f"{datos['id']}.png")
    dibujar(nivel, datos, url, salida)
    if guardar_registro:
        with open(os.path.join(EMITIDAS, "registro.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps({**datos, "url": url}, ensure_ascii=False) + "\n")
    return datos, url, salida


def emitir(args):
    try:
        _, url, salida = crear(args.nombre, args.nivel, args.monto, args.fecha)
    except ValueError as e:
        sys.exit(str(e))
    print(f"Insignia: {salida}")
    print(f"Link para verificar: {url}")


def revocar(args):
    lista = []
    if os.path.exists(REVOCADAS):
        with open(REVOCADAS, encoding="utf-8") as f:
            lista = json.load(f)
    if args.id not in lista:
        lista.append(args.id)
    with open(REVOCADAS, "w", encoding="utf-8") as f:
        json.dump(lista, f, indent=1)
        f.write("\n")
    print(f"Revocada {args.id}. Sube revocadas.json para que la página lo sepa.")


def main():
    p = argparse.ArgumentParser(description="Insignias verificables (Ed25519)")
    sp = p.add_subparsers(dest="cmd", required=True)
    sp.add_parser("init").set_defaults(fn=init)
    e = sp.add_parser("emitir")
    e.add_argument("--nombre", required=True)
    e.add_argument("--nivel", required=True)
    e.add_argument("--monto", type=int)
    e.add_argument("--fecha", help="AAAA-MM-DD (por defecto hoy)")
    e.set_defaults(fn=emitir)
    r = sp.add_parser("revocar")
    r.add_argument("id")
    r.set_defaults(fn=revocar)
    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
