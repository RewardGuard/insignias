#!/usr/bin/env python3
"""
Emite y envía insignias sin que tengas que hacer nada.

Lo corre GitHub Actions (.github/workflows/insignias.yml):
  - Cada 30 minutos revisa el Gmail de la cuenta de Vaki buscando correos de aportes nuevos.
    Si entiende el correo (nombre, monto, nivel), firma la insignia y se la manda por correo
    a quien donó. Si Vaki no trae el correo de quien donó, te la manda a ti para reenviarla.
    Si no entiende el correo, te avisa para que la emitas a mano.
    Cada correo procesado queda con la etiqueta "insignias/emitida" o "insignias/revisar",
    así nunca se emite dos veces.
  - A mano (Actions → Insignias → Run workflow) con nombre, nivel, monto y correo.

Secretos necesarios en el repo: BADGE_PRIVATE_KEY, GMAIL_CLIENT_ID, GMAIL_CLIENT_SECRET,
GMAIL_REFRESH_TOKEN. Los guarda scripts/configurar_secretos.py desde tu compu.

Este repo es público: los registros de Actions también lo son. Por eso aquí nunca se
imprimen nombres ni correos, solo el ID de cada insignia.
"""
import base64
import json
import os
import re
import sys
from email.message import EmailMessage

import requests

import emitir

GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me"
BUSQUEDA = os.environ.get(
    "VAKI_QUERY",
    "from:vaki.co newer_than:14d -label:insignias-emitida -label:insignias-revisar -label:insignias-no-aporte",
)
# Palabras que suelen venir en un aviso de aporte (no en publicidad ni en avisos de cuenta)
PISTAS_APORTE = re.compile(r"aport|don(ó|o|aci)|apoy|vaker|suscri|patrocin", re.I)
NIVELES_TXT = {"bronce": "bronce", "plata": "plata", "oro": "oro", "platino": "platino"}
MONTOS_MENSUALES = {50: "bronce", 100: "plata", 250: "oro", 500: "platino"}
MINIMO_UNICO = 100  # la recompensa Impulsor es desde $100


def token_acceso() -> str:
    r = requests.post("https://oauth2.googleapis.com/token", data={
        "client_id": os.environ["GMAIL_CLIENT_ID"],
        "client_secret": os.environ["GMAIL_CLIENT_SECRET"],
        "refresh_token": os.environ["GMAIL_REFRESH_TOKEN"],
        "grant_type": "refresh_token",
    }, timeout=30)
    if r.status_code != 200:
        sys.exit(f"No pude renovar el acceso a Gmail ({r.status_code}). "
                 "Si dice invalid_grant, vuelve a correr scripts/configurar_secretos.py.")
    return r.json()["access_token"]


class Gmail:
    def __init__(self):
        self.h = {"Authorization": f"Bearer {token_acceso()}"}
        self._labels = None

    def get(self, path, **params):
        r = requests.get(f"{GMAIL}/{path}", headers=self.h, params=params, timeout=30)
        r.raise_for_status()
        return r.json()

    def post(self, path, body):
        r = requests.post(f"{GMAIL}/{path}", headers=self.h, json=body, timeout=60)
        r.raise_for_status()
        return r.json()

    def yo(self) -> str:
        return self.get("profile")["emailAddress"]

    def etiqueta(self, nombre: str) -> str:
        if self._labels is None:
            self._labels = {l["name"]: l["id"] for l in self.get("labels").get("labels", [])}
        if nombre not in self._labels:
            self._labels[nombre] = self.post("labels", {"name": nombre})["id"]
        return self._labels[nombre]

    def marcar(self, msg_id: str, nombre: str):
        self.post(f"messages/{msg_id}/modify", {"addLabelIds": [self.etiqueta(nombre)]})

    def buscar(self, q: str):
        return self.get("messages", q=q, maxResults=50).get("messages", [])

    def leer(self, msg_id: str) -> dict:
        m = self.get(f"messages/{msg_id}", format="full")
        headers = {h["name"].lower(): h["value"] for h in m["payload"].get("headers", [])}
        return {"id": msg_id, "subject": headers.get("subject", ""), "from": headers.get("from", ""),
                "text": texto_de(m["payload"])}

    def enviar(self, para: str, asunto: str, cuerpo: str, adjunto: str = None):
        msg = EmailMessage()
        msg["To"] = para
        msg["Subject"] = asunto
        msg.set_content(cuerpo)
        if adjunto:
            with open(adjunto, "rb") as f:
                msg.add_attachment(f.read(), maintype="image", subtype="png",
                                   filename=os.path.basename(adjunto))
        raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
        self.post("messages/send", {"raw": raw})


def texto_de(payload) -> str:
    """Junta el texto del correo; si solo hay HTML, le quita las etiquetas."""
    partes, html = [], []

    def recorrer(p):
        mime = p.get("mimeType", "")
        data = p.get("body", {}).get("data")
        if data:
            t = base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", "replace")
            (partes if mime == "text/plain" else html if mime == "text/html" else []).append(t)
        for sub in p.get("parts", []) or []:
            recorrer(sub)

    recorrer(payload)
    if partes:
        return "\n".join(partes)
    t = "\n".join(html)
    t = re.sub(r"(?is)<(script|style).*?</\1>", " ", t)
    t = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>", "\n", t)
    t = re.sub(r"<[^>]+>", " ", t)
    t = re.sub(r"&nbsp;", " ", t)
    return re.sub(r"[ \t]+", " ", t)


def entender(correo: dict, yo: str):
    """Saca (nombre, nivel, monto, correo_donante) de un aviso de Vaki, o None si no está claro."""
    texto = correo["subject"] + "\n" + correo["text"]
    if not PISTAS_APORTE.search(texto):
        return "no_es_aporte"

    montos = [int(float(m.replace(",", ""))) for m in re.findall(r"\$\s?([\d][\d,]*(?:\.\d{1,2})?)", texto)]
    montos = [m for m in montos if 17 <= m <= 1_000_000]
    monto = montos[0] if montos else None

    nivel = None
    for palabra, n in NIVELES_TXT.items():
        if re.search(rf"\b(patrocinador\s+)?{palabra}\b", texto, re.I) and re.search(r"suscri|patrocin|mensual|al mes", texto, re.I):
            nivel = n
            break
    if nivel is None and re.search(r"suscri|mensual|al mes", texto, re.I) and monto in MONTOS_MENSUALES:
        nivel = MONTOS_MENSUALES[monto]
    if nivel is None and monto and monto >= MINIMO_UNICO:
        nivel = "impulsor"

    nombre = None
    palabra = r"[A-ZÁÉÍÓÚÑ][a-záéíóúñü.'-]+"
    verbo = r"(?i:(?:ha\s+)?(?:te\s+)?(?:apoy|aport|don|se\s+suscrib|hizo))"
    patrones = [
        (r"(?i:nombre(?: del vaker)?|vaker|donante|aportante|patrocinador)\s*[:：]\s*([^\n<]{2,60})", 0),
        (rf"(?:^|\n)\s*({palabra}(?:\s+{palabra}){{0,3}})\s+{verbo}", re.M),
    ]
    for patron, flags in patrones:
        for m in re.finditer(patron, texto, flags):
            cand = m.group(1).strip(" .,:;")
            if cand.split()[0].lower() in {"recibiste", "hola", "tu", "un", "una", "alguien", "nuevo", "nueva", "gracias"}:
                continue
            nombre = cand
            break
        if nombre:
            break
    if nombre and re.search(r"an[oó]nim", nombre, re.I):
        nombre = None

    correos = re.findall(r"[\w.+-]+@[\w-]+\.[\w.-]+", correo["text"])
    correos = [c for c in correos if "vaki" not in c.lower() and c.lower() != yo.lower()
               and not c.lower().startswith(("no-reply", "noreply", "soporte", "support", "hola@"))]
    donante = correos[0] if correos else None

    if not monto:
        # Sin una cantidad de dinero no es un aviso de aporte (bienvenidas, tips, avisos de cuenta)
        return "no_es_aporte"
    if not (nombre and nivel):
        return None
    return nombre, nivel, monto, donante


CUERPO_DONANTE = """¡Hola, {nombre}!

Gracias por apoyar el Robot que escribe con tu letra. Te mando tu insignia {nivel_txt}: es la imagen adjunta.

Lleva una firma digital, así que nadie la puede falsificar. Puedes comprobar que es auténtica escaneando el QR o abriendo este link:
{url}

Cada avance del robot lo voy a contar en la Vaki: https://vaki.co/vaki/robot-que-escribe-con-tu-letra

El equipo del robot
"""


def emitir_y_enviar(g: Gmail, yo: str, nombre, nivel, monto, donante):
    datos, url, png = emitir.crear(nombre, nivel, monto, guardar_registro=False)
    nivel_txt = f"{datos['nivel']} (${datos['monto']:,} MXN" + (" al mes)" if datos["tipo"] == "mensual" else ")")
    cuerpo = CUERPO_DONANTE.format(nombre=datos["nombre"], nivel_txt=nivel_txt, url=url)
    if donante:
        g.enviar(donante, "Tu insignia del Robot que escribe con tu letra", cuerpo, png)
        g.enviar(yo, f"Insignia {datos['id']} enviada",
                 f"Emití y envié la insignia {datos['nivel']} ({datos['id']}) a {datos['nombre']} <{donante}>.\n{url}", png)
    else:
        g.enviar(yo, f"Reenvía la insignia {datos['id']} a {datos['nombre']}",
                 "Vaki no incluyó el correo de quien donó. Reenvíale este mensaje (o la imagen y el link):\n\n" + cuerpo, png)
    print(f"Insignia {datos['id']} emitida ({datos['nivel']}) y {'enviada' if donante else 'mandada a ti para reenviar'}.")


def manual(g: Gmail, yo: str):
    nombre = os.environ.get("IN_NOMBRE", "").strip()
    nivel = os.environ.get("IN_NIVEL", "").strip().lower()
    monto = os.environ.get("IN_MONTO", "").strip()
    donante = os.environ.get("IN_CORREO", "").strip() or None
    if not nombre or not nivel:
        sys.exit("Faltan nombre o nivel.")
    emitir_y_enviar(g, yo, nombre, nivel, int(monto) if monto else None, donante)


def automatico(g: Gmail, yo: str):
    mensajes = g.buscar(BUSQUEDA)
    print(f"Correos de Vaki por revisar: {len(mensajes)}")
    for m in mensajes:
        correo = g.leer(m["id"])
        r = entender(correo, yo)
        if r == "no_es_aporte":
            g.marcar(m["id"], "insignias/no-aporte")
            continue
        if r is None:
            g.marcar(m["id"], "insignias/revisar")
            g.enviar(yo, "Revisa este aporte: no pude leer los datos",
                     "Llegó un correo de Vaki que parece un aporte, pero no encontré nombre, monto o nivel.\n"
                     "Emite la insignia a mano en GitHub: Actions → Insignias → Run workflow.\n\n"
                     f"Asunto: {correo['subject']}\n\n{correo['text'][:4000]}")
            print("Un aporte quedó para revisar a mano.")
            continue
        nombre, nivel, monto, donante = r
        emitir_y_enviar(g, yo, nombre, nivel, monto, donante)
        g.marcar(m["id"], "insignias/emitida")


def main():
    faltan = [k for k in ("BADGE_PRIVATE_KEY", "GMAIL_CLIENT_ID", "GMAIL_CLIENT_SECRET", "GMAIL_REFRESH_TOKEN")
              if not os.environ.get(k)]
    if faltan:
        print("Todavía no están los secretos: " + ", ".join(faltan) + ". Corre scripts/configurar_secretos.py.")
        return
    g = Gmail()
    yo = g.yo()
    if os.environ.get("IN_NOMBRE"):
        manual(g, yo)
    else:
        automatico(g, yo)


if __name__ == "__main__":
    main()
