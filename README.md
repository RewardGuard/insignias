# Insignias verificables · Robot que escribe con tu letra

Cada insignia lleva un QR que abre `index.html` con el código de la insignia firmado con Ed25519.
La página revisa la firma con `llave_publica.txt`. Si alguien cambia el nombre, el nivel o el monto,
o se inventa una insignia, la página dice "falsa". Solo quien tiene `llave_privada.key` puede emitir.

## Una sola vez

1. `pip install "qrcode[pil]" pillow`
2. `python emitir.py init` crea `llave_privada.key` y `llave_publica.txt`.
   - **`llave_privada.key` nunca se sube** (ya está en `.gitignore`). Haz una copia en una USB o en un lugar seguro: si la pierdes, ya no puedes emitir insignias que coincidan con las anteriores.
3. Crea un repo **público** en GitHub (por ejemplo `insignias`), sube todo menos la llave privada y activa
   GitHub Pages (Settings → Pages → Deploy from branch → `main` / root).
4. Pon la dirección de tu página en `config.json` → `url_verificar` (por ejemplo `https://tu-usuario.github.io/insignias/`).

## Cada vez que alguien aporta

```
python emitir.py emitir --nombre "Ana López" --nivel plata
python emitir.py emitir --nombre "Luis Pérez" --nivel impulsor --monto 350
```

Niveles: `bronce` ($50/mes), `plata` ($100/mes), `oro` ($250/mes), `platino` ($500/mes) e `impulsor` (aporte único, con `--monto`).

Se crea `emitidas/<id>.png` con la insignia y su QR. Mándale esa imagen y el link a la persona.
`emitidas/registro.jsonl` guarda la lista de lo que emitiste (no se sube).

## Anular una insignia

`python emitir.py revocar <id>` y sube `revocadas.json`. La página la marcará como revocada.

## Automático (GitHub Actions)

`.github/workflows/insignias.yml` corre cada 30 minutos: lee los avisos de aportes de Vaki en Gmail,
firma la insignia y se la manda por correo a quien donó (o a ti para reenviar, si Vaki no trae su correo).
Si un aviso no se entiende, te llega un correo para emitirla a mano desde **Actions → Insignias → Run workflow**.

Configuración, una sola vez, en tu Mac desde esta carpeta:

```
python3 scripts/configurar_secretos.py
```

Guarda en el repo los secretos `BADGE_PRIVATE_KEY` y `GMAIL_*` sin mostrarlos. Los registros de Actions
son públicos, por eso el script nunca imprime nombres ni correos.
