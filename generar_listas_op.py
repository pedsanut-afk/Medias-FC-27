"""Mercado FC 27 · Generador de listas de Ventas Infladas (OP Selling).

Genera 6 listas de 95 cartas UNICAS (1 copia por jugador) desde fut.gg:
  - 100k  (~1.050 / carta)
  - 250k  (~2.630 / carta)
  - 500k  (~5.260 / carta)
  - 1M    (~10.525 / carta)
  - 2M    (~21.050 / carta)
  - 5M    (~52.630 / carta)

Si en el rango inicial no hay 95 cartas unicas, amplia el rango automaticamente
(siguiendo el paso 5 de la guia de OP Selling) hasta completar las 95.
"""
import argparse
import html as html_lib
import json
import re
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

AQUI = Path(__file__).resolve().parent
DATOS = AQUI / "datos"
SALIDA_JSON = DATOS / "listas_op.json"
PLANTILLA_OP = AQUI / "plantilla_op.html"
WEB_OP = AQUI / "ventas-infladas.html"

TAMANO_LISTA = 95

# Presupuesto -> (id, etiqueta, presupuesto, precio_objetivo, rangos_progresivos [(min, max), ...])
PRESUPUESTOS = [
    ("100k", "100K", 100_000, 1_050, [(750, 1_400), (650, 1_700), (500, 2_000)]),
    ("250k", "250K", 250_000, 2_650, [(2_000, 3_300), (1_700, 3_800), (1_400, 4_500)]),
    ("500k", "500K", 500_000, 5_250, [(4_200, 6_500), (3_600, 7_500), (3_000, 8_500)]),
    ("1M",   "1M", 1_000_000, 10_500, [(8_500, 13_000), (7_200, 15_000), (6_000, 17_500)]),
    ("2M",   "2M", 2_000_000, 21_000, [(16_500, 26_000), (14_000, 31_000), (11_500, 38_000)]),
    ("5M",   "5M", 5_000_000, 52_500, [(40_000, 68_000), (32_000, 85_000), (25_000, 110_000), (20_000, 140_000)]),
]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
}

PATRON_CARTA = re.compile(
    r'eaId:(\d+),overall:(\d+),commonName:"([^"]*)",cardName:"([^"]*)",rarityName:"([^"]*)"'
    r'[^}]*?url:"([^"]+)",cardImageUrl:"([^"]+)"'
)


def descargar_pagina(min_p, max_p, page):
    url = f"https://www.fut.gg/players/?page={page}&market_players=true&price__gte={min_p}&price__lte={max_p}"
    req = urllib.request.Request(url, headers=HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return ""
        raise


def obtener_lista_95(min_max_rangos):
    vistos_ea = set()
    vistos_nombre = set()
    cartas = []
    rango_usado = min_max_rangos[0]

    for mn, mx in min_max_rangos:
        rango_usado = (mn, mx)
        for page in range(1, 8):
            if len(cartas) >= TAMANO_LISTA:
                break
            body = descargar_pagina(mn, mx, page)
            if not body:
                break
            encontradas = PATRON_CARTA.findall(body)
            if not encontradas:
                break
            for ea_id, ovr, common, card_name, rarity, rel_url, img_url in encontradas:
                if len(cartas) >= TAMANO_LISTA:
                    break
                nombre = html_lib.unescape((card_name or common).strip())
                clave_nombre = nombre.lower()
                # Regla OP Selling: 1 sola copia de cada jugador (no repetir jugador)
                if ea_id in vistos_ea or clave_nombre in vistos_nombre:
                    continue
                vistos_ea.add(ea_id)
                vistos_nombre.add(clave_nombre)
                cartas.append({
                    "id": ea_id,
                    "nombre": nombre,
                    "media": int(ovr),
                    "rareza": html_lib.unescape(rarity.strip()),
                    "url": "https://www.fut.gg" + rel_url,
                    "img": img_url,
                })
            time.sleep(0.15)
        if len(cartas) >= TAMANO_LISTA:
            break

    return cartas, rango_usado


def generar_html(datos):
    if not PLANTILLA_OP.exists():
        return
    js = json.dumps(datos, ensure_ascii=False).replace("<", "\\u003c")
    html = PLANTILLA_OP.read_text(encoding="utf-8").replace("/*__DATOS_OP__*/null", js)
    WEB_OP.write_text(html, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description="Genera las 6 listas de 95 cartas para Ventas Infladas.")
    parser.add_argument("--solo-html", action="store_true", help="Regenerar ventas-infladas.html desde listas_op.json")
    args = parser.parse_args()

    if args.solo_html and SALIDA_JSON.exists():
        datos = json.loads(SALIDA_JSON.read_text(encoding="utf-8"))
        generar_html(datos)
        print("ventas-infladas.html regenerado desde datos/listas_op.json")
        return

    DATOS.mkdir(parents=True, exist_ok=True)
    resultado = {
        "generado": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "tamano_lista": TAMANO_LISTA,
        "listas": [],
    }

    for lid, etiqueta, presupuesto, objetivo, rangos in PRESUPUESTOS:
        print(f"Generando lista {etiqueta} ({TAMANO_LISTA} cartas)...", flush=True)
        cartas, (mn, mx) = obtener_lista_95(rangos)
        print(f"  -> {len(cartas)} cartas unicas (rango {mn:,}-{mx:,})", flush=True)
        resultado["listas"].append({
            "id": lid,
            "etiqueta": etiqueta,
            "presupuesto": presupuesto,
            "precio_objetivo": objetivo,
            "rango_min": mn,
            "rango_max": mx,
            "url_futgg": f"https://www.fut.gg/players/?page=1&market_players=true&price__gte={mn}&price__lte={mx}",
            "cartas": cartas,
        })

    SALIDA_JSON.write_text(json.dumps(resultado, ensure_ascii=False, indent=2), encoding="utf-8")
    generar_html(resultado)
    print(f"Listo: {SALIDA_JSON.name} y {WEB_OP.name} actualizados.")


if __name__ == "__main__":
    main()
