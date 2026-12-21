"""Mercado FC 27 · Generador de listas de Ventas Infladas (OP Selling) desde FUTBIN.

Genera 6 listas de 95 cartas UNICAS (1 copia por jugador) ordenadas por
POPULARIDAD en FUTBIN, con el precio real exacto de Console de cada carta:
  - 100K  (~1.050 / carta)
  - 250K  (~2.630 / carta)
  - 500K  (~5.260 / carta)
  - 1M    (~10.525 / carta)
  - 2M    (~21.050 / carta)
  - 5M    (~52.630 / carta)

Uso:
  python generar_listas_op.py             -> descarga de FUTBIN, genera HTML y sube a GitHub
  python generar_listas_op.py --sin-push  -> genera localmente sin subir a GitHub
  python generar_listas_op.py --solo-html -> regenera ventas-infladas.html desde listas_op.json
"""
import argparse
import html as html_lib
import json
import re
import subprocess
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

AQUI = Path(__file__).resolve().parent
DATOS = AQUI / "datos"
SALIDA_JSON = DATOS / "listas_op.json"
PLANTILLA_OP = AQUI / "plantilla_op.html"
WEB_OP = AQUI / "ventas-infladas.html"

TAMANO_LISTA = 95

# (id, etiqueta, presupuesto, precio_objetivo, rangos_progresivos [(min, max), ...])
PRESUPUESTOS = [
    ("100k", "100K", 100_000, 1_050, [(750, 1_400), (600, 1_800)]),
    ("250k", "250K", 250_000, 2_650, [(1_700, 3_800), (1_400, 4_500)]),
    ("500k", "500K", 500_000, 5_250, [(3_400, 7_800), (2_800, 9_000)]),
    ("1M",   "1M", 1_000_000, 10_500, [(7_500, 14_500), (6_000, 18_000)]),
    ("2M",   "2M", 2_000_000, 21_000, [(15_000, 29_000), (12_000, 36_000)]),
    ("5M",   "5M", 5_000_000, 52_500, [(32_000, 85_000), (24_000, 115_000)]),
    ("10M",  "10M", 10_000_000, 105_000, [(70_000, 160_000), (55_000, 210_000)]),
]

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
}


def parsear_km(texto):
    s = re.sub(r"\s+", "", texto or "").replace(",", "")
    m = re.match(r"^([\d.]+)([KM]?)$", s, re.I)
    if not m:
        return 0
    return round(float(m.group(1)) * {"": 1, "K": 1000, "M": 1000000}[m.group(2).upper()])


def descargar_pagina_futbin(min_p, max_p, page):
    url = f"https://www.futbin.com/27/players?page={page}&ps_price={min_p}-{max_p}&sort=likes&order=desc"
    for intento in range(1, 4):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.read().decode("utf-8", "ignore")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return ""
            if intento == 3:
                raise
            espera = 8 * intento
            print(f"    (pausa {espera}s por limite HTTP {e.code}...)", flush=True)
            time.sleep(espera)
        except Exception:
            if intento == 3:
                raise
            time.sleep(4)
    return ""


def parsear_filas_futbin(body):
    rows = re.findall(r'<tr[^>]*class="[^"]*player-row[^"]*"[^>]*>(.*?)</tr>', body, re.S)
    cartas = []
    for r in rows:
        m_url = re.search(r'href="(/27/player/(\d+)/[^"]+)"', r)
        m_name = re.search(r'table-player-name[^>]*>([^<]+)<', r)
        m_rat = re.search(r'playercard-s-27-rating[^>]*>\s*(\d+)', r)
        m_img = re.search(
            r'class="playercard-s-(?:base|dynamic)-img[^"]*"[^>]*src="([^"]+)"|src="([^"]+)"[^>]*class="playercard-s-(?:base|dynamic)-img',
            r,
        )
        prices = re.findall(r'class="[^"]*price[^"]*"[^>]*>\s*([^<\s][^<]{0,18})<', r, re.I)
        m_pop = re.search(r'table-popularity[^>]*>.*?(-?\d+)', r, re.S)

        if not (m_url and m_name and m_rat and prices):
            continue
        precio_ps = parsear_km(prices[0])
        if precio_ps < 200:
            continue
        pop = int(m_pop.group(1)) if m_pop else 0
        img_url = html_lib.unescape((m_img.group(1) or m_img.group(2))) if m_img else ""
        nombre = html_lib.unescape(m_name.group(1).strip())
        m_bg = re.search(r'cards/tiny/([^?"]+)', r)
        bg_slug = m_bg.group(1).lower() if m_bg else ""
        es_ww = bool(re.search(r"winter|wildcard", bg_slug, re.I)) or bool(re.search(r"winter[\s_-]*wildcard", r, re.I))
        cartas.append({
            "id": m_url.group(2),
            "nombre": nombre,
            "media": int(m_rat.group(1)),
            "rareza": f"Pop. {pop}",
            "pop": pop,
            "es_ww": es_ww,
            "precio": precio_ps,
            "url": "https://www.futbin.com" + m_url.group(1),
            "img": img_url,
        })
    return cartas


def obtener_lista_95_futbin(min_max_rangos, excluir_ww=False):
    vistos_id = set()
    vistos_nombre = set()
    cartas = []
    rango_usado = min_max_rangos[0]

    for min_pop in (10, 0):
        for mn, mx in min_max_rangos:
            if len(cartas) >= TAMANO_LISTA:
                break
            rango_usado = (mn, mx)
            for page in range(1, 8):
                if len(cartas) >= TAMANO_LISTA:
                    break
                body = descargar_pagina_futbin(mn, mx, page)
                if not body:
                    break
                encontradas = parsear_filas_futbin(body)
                if not encontradas:
                    break
                for c in encontradas:
                    if len(cartas) >= TAMANO_LISTA:
                        break
                    if excluir_ww and c.get("es_ww"):
                        continue
                    if c["pop"] <= min_pop and min_pop > 0:
                        continue
                    clave_nom = c["nombre"].lower()
                    if c["id"] in vistos_id or clave_nom in vistos_nombre:
                        continue
                    vistos_id.add(c["id"])
                    vistos_nombre.add(clave_nom)
                    c_limpia = {k: v for k, v in c.items() if k != "es_ww"}
                    cartas.append(c_limpia)
                if min_pop > 0 and encontradas[-1]["pop"] <= min_pop:
                    break
                time.sleep(4.0)
        if len(cartas) >= TAMANO_LISTA:
            break

    cartas.sort(key=lambda c: (c.get("precio", 0), c.get("nombre", "")))
    return cartas, rango_usado


def norm_nombre(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def actualizar_precios_lista(lista_existente, rangos):
    """Mantiene EXACTAMENTE las mismas 95 cartas y solo actualiza el campo 'precio'
    buscando sus precios actuales en FUTBIN dentro de los rangos de esa lista."""
    cartas_fb = []
    vistos = set()
    for mn, mx in rangos:
        for page in range(1, 6):
            body = descargar_pagina_futbin(mn, mx, page)
            if not body:
                break
            encontradas = parsear_filas_futbin(body)
            if not encontradas:
                break
            for c in encontradas:
                if c["id"] not in vistos:
                    vistos.add(c["id"])
                    cartas_fb.append(c)
            time.sleep(4.0)

    # Indexar precios de FUTBIN por (nombre normalizado, media) y por tokens de apellido + media
    por_exacto = {}
    por_media = {}
    for c in cartas_fb:
        nn = norm_nombre(c["nombre"])
        por_exacto[(nn, c["media"])] = c["precio"]
        por_media.setdefault(c["media"], []).append((nn, c["precio"]))

    actualizadas = 0
    for carta in lista_existente["cartas"]:
        nn = norm_nombre(carta["nombre"])
        m = int(carta["media"])
        precio = por_exacto.get((nn, m))
        if precio is None:
            # Coincidencia parcial por nombre corto (ej. "Mbeumo" dentro de "Bryan Mbeumo") con misma media
            for fb_nom, fb_precio in por_media.get(m, []):
                if nn and (nn in fb_nom or fb_nom in nn):
                    precio = fb_precio
                    break
        if precio:
            carta["precio"] = precio
            actualizadas += 1
    return actualizadas


PATRON_FUTGG = re.compile(
    r'eaId:(\d+),overall:(\d+),commonName:"([^"]*)",cardName:"([^"]*)",rarityName:"([^"]*)"'
    r'[^}]*?url:"([^"]+)",cardImageUrl:"([^"]+)"'
)


def descargar_fotos_futgg(rangos_lista):
    """Descarga un indice de cartas completas HD de fut.gg para los rangos de precio dados."""
    por_media = {}
    vistos = set()
    for mn, mx in rangos_lista:
        for page in range(1, 7):
            url = f"https://www.fut.gg/players/?page={page}&market_players=true&price__gte={mn}&price__lte={mx}"
            try:
                req = urllib.request.Request(url, headers=HEADERS)
                with urllib.request.urlopen(req, timeout=20) as r:
                    body = r.read().decode("utf-8", "ignore")
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    break
                continue
            except Exception:
                continue
            encontradas = PATRON_FUTGG.findall(body)
            if not encontradas:
                break
            for ea_id, ovr, common, card_name, rarity, rel_url, img_url in encontradas:
                if ea_id in vistos:
                    continue
                vistos.add(ea_id)
                m = int(ovr)
                noms = {norm_nombre(html_lib.unescape(common)), norm_nombre(html_lib.unescape(card_name))}
                noms.discard("")
                por_media.setdefault(m, []).append((noms, img_url, html_lib.unescape(rarity)))
            time.sleep(0.1)
    return por_media


def buscar_foto_futgg_individual(nombre, media):
    """Busca una carta concreta en fut.gg por apellido/nombre y media exacta."""
    partes = [p for p in norm_nombre(nombre).split() if len(p) >= 3]
    # Probar primero el apellido principal (penultimo o ultimo) y luego el nombre completo
    candidatos_busq = []
    if len(partes) >= 2:
        candidatos_busq.append(partes[-1])
        candidatos_busq.append(partes[0])
    elif partes:
        candidatos_busq.append(partes[0])

    nn = norm_nombre(nombre)
    toks_c = set(nn.split())
    for q in candidatos_busq:
        url = (
            f"https://www.fut.gg/players/?page=1&overall__gte={media}&overall__lte={media}"
            f"&name={urllib.parse.quote(q)}"
        )
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=15) as r:
                body = r.read().decode("utf-8", "ignore")
        except Exception:
            continue
        encontradas = PATRON_FUTGG.findall(body)
        mejor_img = None
        mejor_score = 0
        for ea_id, ovr, common, card_name, rarity, rel_url, img_url in encontradas:
            if int(ovr) != media:
                continue
            for raw_n in (common, card_name):
                ng = norm_nombre(html_lib.unescape(raw_n))
                if not ng:
                    continue
                if ng == nn:
                    return img_url
                if ng in nn or nn in ng:
                    if 80 > mejor_score:
                        mejor_score = 80
                        mejor_img = img_url
                else:
                    com = set(ng.split()) & toks_c
                    if any(len(t) >= 4 for t in com):
                        sc = 50 + len(com) * 10
                        if sc > mejor_score:
                            mejor_score = sc
                            mejor_img = img_url
        if mejor_img:
            return mejor_img
        time.sleep(0.1)
    return None


def aplicar_fotos_futgg(datos):
    """Rellena las fotos de cartas completas HD desde fut.gg para todas las listas en datos."""
    rangos_todos = [
        (500, 1_800), (1_400, 4_500), (3_400, 8_500),
        (7_500, 16_000), (15_000, 32_000), (30_000, 110_000), (70_000, 220_000),
    ]
    print("Descargando indice de fotos HD desde fut.gg...", flush=True)
    por_media = descargar_fotos_futgg(rangos_todos)
    total_cartas = 0
    con_futgg = 0

    for lista in datos.get("listas", []):
        for c in lista.get("cartas", []):
            total_cartas += 1
            if c.get("img", "").startswith("https://game-assets.fut.gg/"):
                con_futgg += 1
                continue
            if c.get("img"):
                c["img"] = html_lib.unescape(c["img"])
            m = int(c["media"])
            nn = norm_nombre(c["nombre"])
            tokens_c = set(nn.split())
            mejor_img = None
            mejor_score = 0
            for noms_gg, img_gg, rar_gg in por_media.get(m, []):
                for ng in noms_gg:
                    if ng == nn:
                        mejor_img = img_gg
                        mejor_score = 100
                        break
                    if ng and (ng in nn or nn in ng):
                        score = 80
                        if score > mejor_score:
                            mejor_score = score
                            mejor_img = img_gg
                    else:
                        toks_g = set(ng.split())
                        comunes = toks_g & tokens_c
                        if any(len(t) >= 4 for t in comunes):
                            score = 50 + len(comunes) * 10
                            if score > mejor_score:
                                mejor_score = score
                                mejor_img = img_gg
                if mejor_score == 100:
                    break
            if not mejor_img:
                mejor_img = buscar_foto_futgg_individual(c["nombre"], m)
            if mejor_img:
                c["img"] = mejor_img
                con_futgg += 1
    print(f"Fotos HD de fut.gg aplicadas en {con_futgg}/{total_cartas} cartas.", flush=True)
    return con_futgg, total_cartas


def generar_html(datos):
    if not PLANTILLA_OP.exists():
        return
    js = json.dumps(datos, ensure_ascii=False).replace("<", "\\u003c")
    html = PLANTILLA_OP.read_text(encoding="utf-8").replace("/*__DATOS_OP__*/null", js)
    WEB_OP.write_text(html, encoding="utf-8")


def publicar_en_github(fecha_str):
    if not (AQUI / ".git").exists():
        return
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    def run_git(*args):
        return subprocess.run(
            ["git", *args],
            cwd=str(AQUI),
            capture_output=True,
            text=True,
            creationflags=flags,
            timeout=60,
        )

    # Sincronizar primero por si GitHub Actions subio capturas de medias
    run_git("pull", "--rebase", "--autostash", "origin", "main")
    run_git("add", "datos/listas_op.json", "ventas-infladas.html")
    if run_git("diff", "--cached", "--quiet").returncode == 0:
        print("GitHub: sin cambios nuevos en listas OP.")
        return
    r_c = run_git("commit", "-m", f"Actualizar listas Ventas Infladas (FUTBIN) {fecha_str}")
    if r_c.returncode != 0:
        print("Aviso git commit:", r_c.stderr.strip())
        return
    r_p = run_git("push", "origin", "main")
    if r_p.returncode == 0:
        print("GitHub Pages actualizado automaticamente (git push OK).")
    else:
        print("Aviso git push:", r_p.stderr.strip())


def main():
    parser = argparse.ArgumentParser(description="Actualiza precios (o regenera listas) de Ventas Infladas desde FUTBIN.")
    parser.add_argument("--solo-html", action="store_true", help="Regenerar ventas-infladas.html desde listas_op.json")
    parser.add_argument("--sin-push", action="store_true", help="No subir automaticamente a GitHub")
    parser.add_argument("--lista", help="Actualizar solo una lista: 100k, 250k, 500k, 1M, 2M o 5M")
    parser.add_argument("--espera-min", type=int, default=20, help="Minutos de pausa entre listas (defecto: 20)")
    parser.add_argument("--regenerar-listas", action="store_true", help="Cambiar los 95 jugadores por una lista nueva de FUTBIN (por defecto SOLO actualiza precios)")
    parser.add_argument("--solo-fotos", action="store_true", help="Rellenar fotos HD desde fut.gg en las listas guardadas y regenerar HTML")
    parser.add_argument("--excluir-ww", action="store_true", help="Excluir cartas Winter Wildcards (WW)")
    args = parser.parse_args()

    if args.solo_fotos and SALIDA_JSON.exists():
        datos = json.loads(SALIDA_JSON.read_text(encoding="utf-8"))
        aplicar_fotos_futgg(datos)
        SALIDA_JSON.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
        generar_html(datos)
        if not args.sin_push:
            publicar_en_github("fotos HD fut.gg " + datetime.now().strftime("%Y-%m-%d %H:%M"))
        return

    if args.solo_html and SALIDA_JSON.exists():
        datos = json.loads(SALIDA_JSON.read_text(encoding="utf-8"))
        generar_html(datos)
        print("ventas-infladas.html regenerado desde datos/listas_op.json")
        return

    DATOS.mkdir(parents=True, exist_ok=True)

    previas = {}
    if SALIDA_JSON.exists():
        try:
            old = json.loads(SALIDA_JSON.read_text(encoding="utf-8"))
            for l in old.get("listas", []):
                previas[l["id"].lower()] = l
        except Exception:
            pass

    objetivos = PRESUPUESTOS
    if args.lista:
        filtro = args.lista.strip().lower()
        objetivos = [p for p in PRESUPUESTOS if p[0].lower() == filtro]
        if not objetivos:
            raise ValueError(f"Lista desconocida: {args.lista}. Usa: 100k, 250k, 500k, 1M, 2M o 5M.")

    for idx, (lid, etiqueta, presupuesto, objetivo, rangos) in enumerate(objetivos):
        fecha_str = datetime.now().strftime("%Y-%m-%d %H:%M")
        clave = lid.lower()
        try:
            if not args.regenerar_listas and clave in previas and previas[clave].get("cartas"):
                print(f"\n[{fecha_str}] Actualizando SOLO PRECIOS de la lista {etiqueta} (sin cambiar tus 95 cartas)...", flush=True)
                n_act = actualizar_precios_lista(previas[clave], rangos)
                previas[clave]["actualizado"] = fecha_str
                print(f"  -> Precios actualizados en {n_act}/{len(previas[clave]['cartas'])} cartas.", flush=True)
            else:
                sin_ww = args.excluir_ww or (clave == "10m")
                print(f"\n[{fecha_str}] Creando lista nueva {etiqueta} ({TAMANO_LISTA} cartas populares de FUTBIN{' sin WW' if sin_ww else ''})...", flush=True)
                cartas, (mn, mx) = obtener_lista_95_futbin(rangos, excluir_ww=sin_ww)
                total_real = sum(c["precio"] for c in cartas)
                print(f"  -> {len(cartas)} cartas unicas | rango {mn:,}-{mx:,} | suma real: {total_real:,}", flush=True)
                previas[clave] = {
                    "id": lid,
                    "etiqueta": etiqueta,
                    "presupuesto": presupuesto,
                    "precio_objetivo": objetivo,
                    "rango_min": mn,
                    "rango_max": mx,
                    "actualizado": fecha_str,
                    "url_futbin": f"https://www.futbin.com/27/players?page=1&ps_price={mn}-{mx}&sort=likes&order=desc",
                    "cartas": cartas,
                }
            listas_ordenadas = [previas[p[0].lower()] for p in PRESUPUESTOS if p[0].lower() in previas]
            resultado = {
                "generado": fecha_str,
                "fuente": "FUTBIN (Console)",
                "tamano_lista": TAMANO_LISTA,
                "listas": listas_ordenadas,
            }
            SALIDA_JSON.write_text(json.dumps(resultado, ensure_ascii=False, indent=2), encoding="utf-8")
            generar_html(resultado)
            if not args.sin_push:
                publicar_en_github(f"precios {etiqueta} {fecha_str}")
        except Exception as exc:
            print(f"  Aviso en lista {etiqueta}: {exc}", flush=True)

        if idx < len(objetivos) - 1 and args.espera_min > 0:
            siguiente = objetivos[idx + 1][1]
            print(f"Esperando {args.espera_min} minutos antes de la lista {siguiente} (Ctrl+C para parar)...", flush=True)
            for min_rest in range(args.espera_min, 0, -1):
                print(f"  ... faltan {min_rest} min para actualizar {siguiente}", end="\r", flush=True)
                time.sleep(60)
            print(" " * 60, end="\r", flush=True)

    print("\nProceso completado.")


if __name__ == "__main__":
    main()
