"""Mercado FC 27 · Capturador automático cada 8 horas (FUTBIN Cheapest Item Score · CPG).

Qué hace:
  1. Descarga https://www.futbin.com/27/squad-building-challenges/cheapest-item-score
     (Console y PC: media, tipo de carta, precio real, jugadores, item_score y CPG).
  2. Guarda el histórico en datos/historico_futbin_cpg.csv y registra el log en datos/registro.log.
  3. Genera informe_futgg.md y el panel visual interactivo panel_futgg.html.

Uso:
  python capturar_futgg.py              -> captura ahora desde FUTBIN y actualiza informe + panel
  python capturar_futgg.py --bucle      -> se queda abierto capturando cada 8 h (19:00, 03:00, 11:00)
  python capturar_futgg.py --solo-panel -> regenera informe y panel con los datos guardados
"""
import argparse
import base64
import csv
import html as html_lib
import json
import re
import statistics
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent
DATOS = AQUI / "datos"
HIST_FUTBIN = DATOS / "historico_futbin_cpg.csv"
EVENTOS_FILE = DATOS / "eventos.json"
LOG = DATOS / "registro.log"
PLANTILLA = AQUI / "plantilla_panel.html"
PANEL = AQUI / "panel_futgg.html"
INDEX = AQUI / "index.html"
INFORME = AQUI / "informe_futgg.md"

CAMPOS_FUTBIN = ["fecha", "plataforma", "media", "tipo", "precio", "jugadores", "item_score", "cpg"]
FMT = "%Y-%m-%d %H:%M"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
}

CONFIG_DEFECTO = {
    "url_futbin": "https://www.futbin.com/27/squad-building-challenges/cheapest-item-score",
    "url_futgg": "https://www.fut.gg/cheapest-by-rating/",
    "plataforma_defecto": "Console",
    "medias": [83, 84, 85, 86, 87, 88, 89, 90, 91],
    "cesta_indice": [84, 85, 86, 87, 88, 89],
    "alerta_cpg": 0.90,
    "alertas_por_media": {},
    "hora_inicio": "19:00",
    "intervalo_horas": 8,
    "item_score_base": {
        "83": 410,
        "84": 830,
        "85": 2100,
        "86": 4100,
        "87": 5500,
        "88": 8300,
        "89": 11000,
        "90": 14000,
        "91": 19000,
    },
}


def cargar_config():
    cfg = dict(CONFIG_DEFECTO)
    ruta = AQUI / "config.json"
    if ruta.exists():
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        if "alerta_cpp" in datos and "alerta_cpg" not in datos:
            datos["alerta_cpg"] = datos["alerta_cpp"]
        cfg.update(datos)
    return cfg


def log(mensaje):
    DATOS.mkdir(parents=True, exist_ok=True)
    linea = f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {mensaje}"
    print(linea, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(linea + "\n")


# ---------- 1. Descarga y extracción de FUTBIN ----------

def descargar_html(url, reintentos=3):
    ultimo_error = None
    for intento in range(1, reintentos + 1):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=20) as resp:
                return resp.read().decode("utf-8", "ignore")
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            ultimo_error = exc
            if intento < reintentos:
                espera = intento * 5
                log(f"Aviso: error al conectar a FUTBIN (intento {intento}/{reintentos}): {exc}. Reintento en {espera}s...")
                time.sleep(espera)
    raise RuntimeError(f"No se pudo descargar {url}: {ultimo_error}")


def limpiar_tags(s):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s or "")).strip()


def parsear_precio_km(texto):
    s = re.sub(r"\s+", "", texto or "").replace(",", "")
    m = re.match(r"^([\d.]+)([KM]?)$", s, re.I)
    if not m:
        return 0
    mult = {"": 1, "K": 1000, "M": 1000000}[m.group(2).upper()]
    return round(float(m.group(1)) * mult)


def extraer_futbin(pagina_html, fecha_str):
    box_idx = pagina_html.find("cheapest-item-score-table-box")
    if box_idx == -1:
        raise ValueError("No se encontró la tabla cheapest-item-score-table-box en FUTBIN.")
    sub = pagina_html[box_idx:]
    tbodies = re.findall(r"<tbody([^>]*)>(.*?)</tbody>", sub, re.S)

    filas = []
    for attrs, body in tbodies[:4]:
        if "cheapest-item-score-rating" not in body:
            continue
        plat = "PC" if "platform-pc-only" in attrs else "Console"
        for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", body, re.S):
            tds = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)
            if len(tds) < 5:
                continue
            m_rat = re.search(r"cheapest-item-score-rating[^>]*>(.*?)<", tr, re.S)
            m_rar = re.search(r"cheapest-item-score-rarity[^>]*>(.*?)<", tr, re.S)
            m_val = re.search(r"cheapest-item-score-value[^>]*>(.*?)<", tds[1], re.S)
            m_is = re.search(r"item_score=(\d+)", tr)
            if not (m_rat and m_rar and m_val):
                continue
            rating = int(re.sub(r"\D", "", limpiar_tags(m_rat.group(1))) or 0)
            rarity = html_lib.unescape(limpiar_tags(m_rar.group(1)))
            precio = parsear_precio_km(limpiar_tags(m_val.group(1)))
            jugadores = int(re.sub(r"\D", "", limpiar_tags(tds[2])) or 0)
            item_score = int(m_is.group(1)) if m_is else 0
            cpg_txt = re.sub(r"[^\d.]", "", limpiar_tags(tds[4]))
            cpg = float(cpg_txt) if cpg_txt else 0.0
            if rating <= 0 or cpg <= 0:
                continue
            filas.append({
                "fecha": fecha_str,
                "plataforma": plat,
                "media": str(rating),
                "tipo": rarity,
                "precio": str(precio),
                "jugadores": str(jugadores),
                "item_score": str(item_score),
                "cpg": f"{cpg:.2f}",
            })
    return filas


def extraer_futgg_oro(pagina_html, cfg, fecha_str):
    """Extrae solo cartas de ORO (rarity 0/1) de fut.gg/cheapest-by-rating/.
    Usa la mediana del Top 5 de oro para evitar precios desfasados de 1 carta
    (si hay <= 2 cartas de oro, como en media 91, usa la mas barata)."""
    bloques = list(re.finditer(r'<div id="rating-(\d+)"', pagina_html))
    if not bloques:
        raise ValueError("No se encontraron bloques de medias (id='rating-XX') en fut.gg.")

    medias_objetivo = set(cfg.get("medias", [83, 84, 85, 86, 87, 88, 89, 90, 91]))
    item_scores = cfg["item_score_base"]
    patron_carta = re.compile(
        r'<a href="/players/[^"]+"[^>]*>.*?'
        r'rarities-level-3-large/(\d+)\.[^)]*\).*?'
        r'<div class="text-white font-bold[^"]*">([^<]+)</div>.*?'
        r'alt="FC Coin"[^/]*/?>([^<]+)</div>',
        re.S,
    )

    filas = []
    for idx, match in enumerate(bloques):
        rating = int(match.group(1))
        if rating not in medias_objetivo:
            continue
        inicio = match.start()
        fin = bloques[idx + 1].start() if idx + 1 < len(bloques) else inicio + 35000
        trozo = pagina_html[inicio:fin]

        oros = []
        for rar_id, nombre_raw, precio_raw in patron_carta.findall(trozo):
            if int(rar_id) not in (0, 1):
                continue
            precio = int(re.sub(r"\D", "", precio_raw) or 0)
            if precio > 0:
                oros.append((html_lib.unescape(nombre_raw.strip()), precio))

        if not oros:
            continue

        oros.sort(key=lambda c: c[1])
        precios_top = [p for _, p in oros[:5]]
        precio_mercado = precios_top[0] if len(precios_top) <= 2 else int(round(statistics.median(precios_top)))
        item_score = int(item_scores.get(str(rating), 0))
        if item_score <= 0:
            continue
        cpg = round(precio_mercado / item_score, 2)

        filas.append({
            "fecha": fecha_str,
            "plataforma": "Console",
            "media": str(rating),
            "tipo": "Gold (fut.gg)",
            "precio": str(precio_mercado),
            "jugadores": str(len(oros)),
            "item_score": str(item_score),
            "cpg": f"{cpg:.2f}",
        })

    return filas


# ---------- 2. Persistencia CSV y eventos ----------

def leer_csv(ruta):
    if not ruta.exists():
        return []
    with open(ruta, encoding="utf-8-sig", newline="") as f:
        filas = list(csv.DictReader(f, delimiter=";"))
    for r in filas:
        if "cpg" not in r and "cpp" in r:
            r["cpg"] = r["cpp"]
    return filas


def extraer_futgg_oro(pagina_html, cfg, fecha_str):
    """Extrae solo cartas de ORO (rarity 0/1) de fut.gg/cheapest-by-rating/.
    Usa la mediana del Top 5 de oro para evitar precios desfasados de 1 carta
    (si hay <= 2 cartas de oro, como en media 91, usa la mas barata)."""
    bloques = list(re.finditer(r'<div id="rating-(\d+)"', pagina_html))
    if not bloques:
        raise ValueError("No se encontraron bloques de medias (id='rating-XX') en fut.gg.")

    medias_objetivo = set(cfg.get("medias", [83, 84, 85, 86, 87, 88, 89, 90, 91]))
    item_scores = cfg["item_score_base"]
    patron_carta = re.compile(
        r'<a href="/players/[^"]+"[^>]*>.*?'
        r'rarities-level-3-large/(\d+)\.[^)]*\).*?'
        r'<div class="text-white font-bold[^"]*">([^<]+)</div>.*?'
        r'alt="FC Coin"[^/]*/?>([^<]+)</div>',
        re.S,
    )

    filas = []
    for idx, match in enumerate(bloques):
        rating = int(match.group(1))
        if rating not in medias_objetivo:
            continue
        inicio = match.start()
        fin = bloques[idx + 1].start() if idx + 1 < len(bloques) else inicio + 35000
        trozo = pagina_html[inicio:fin]

        oros = []
        for rar_id, nombre_raw, precio_raw in patron_carta.findall(trozo):
            if int(rar_id) not in (0, 1):
                continue
            precio = int(re.sub(r"\D", "", precio_raw) or 0)
            if precio > 0:
                oros.append((html_lib.unescape(nombre_raw.strip()), precio))

        if not oros:
            continue

        oros.sort(key=lambda c: c[1])
        precios_top = [p for _, p in oros[:5]]
        precio_mercado = precios_top[0] if len(precios_top) <= 2 else int(round(statistics.median(precios_top)))
        item_score = int(item_scores.get(str(rating), 0))
        if item_score <= 0:
            continue
        cpg = round(precio_mercado / item_score, 2)

        filas.append({
            "fecha": fecha_str,
            "plataforma": "Console",
            "media": str(rating),
            "tipo": "Gold (fut.gg)",
            "precio": str(precio_mercado),
            "jugadores": str(len(oros)),
            "item_score": str(item_score),
            "cpg": f"{cpg:.2f}",
        })

    return filas


def guardar_futbin(nuevas):
    DATOS.mkdir(parents=True, exist_ok=True)
    existentes = [{k: r[k] for k in CAMPOS_FUTBIN} for r in leer_csv(HIST_FUTBIN)]
    claves = {(r["fecha"], r["plataforma"], r["media"], r["tipo"], r["item_score"]) for r in existentes}
    agregadas = 0
    for fila in nuevas:
        clave = (fila["fecha"], fila["plataforma"], fila["media"], fila["tipo"], fila["item_score"])
        if clave not in claves:
            existentes.append({k: fila[k] for k in CAMPOS_FUTBIN})
            claves.add(clave)
            agregadas += 1
    existentes.sort(key=lambda r: (r["fecha"], r["plataforma"], int(r["media"]), float(r["cpg"])))
    with open(HIST_FUTBIN, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CAMPOS_FUTBIN, delimiter=";")
        w.writeheader()
        w.writerows(existentes)
    return existentes, agregadas


def leer_eventos():
    if not EVENTOS_FILE.exists():
        return []
    try:
        data = json.loads(EVENTOS_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def agregar_evento(fecha, tipo, titulo, nota=""):
    DATOS.mkdir(parents=True, exist_ok=True)
    eventos = leer_eventos()
    eventos.append({
        "id": f"ev-{int(time.time() * 1000)}",
        "fecha": fecha,
        "tipo": tipo,
        "titulo": titulo,
        "nota": nota,
    })
    eventos.sort(key=lambda e: e.get("fecha", ""))
    EVENTOS_FILE.write_text(json.dumps(eventos, ensure_ascii=False, indent=2), encoding="utf-8")
    return eventos


# ---------- 3. Análisis ----------

def es_oro(tipo):
    return (tipo or "").strip().lower().startswith("gold")


def series_futbin(filas, plataforma):
    """Por cada media y captura, solo cartas de oro (Gold) con menor CPG en FUTBIN."""
    mejor = {}
    for r in filas:
        if r["plataforma"] != plataforma or not es_oro(r.get("tipo")):
            continue
        clave = (int(r["media"]), r["fecha"])
        if clave not in mejor or float(r["cpg"]) < float(mejor[clave]["cpg"]):
            mejor[clave] = r
    series = {}
    for (media, fecha), r in mejor.items():
        series.setdefault(media, []).append({
            "fecha": datetime.strptime(fecha, FMT),
            "precio": int(r["precio"]),
            "etiqueta": r["tipo"],
            "jugadores": int(r.get("jugadores") or 0),
            "item_score": int(r["item_score"]),
            "cpg": float(r["cpg"]),
        })
    for s in series.values():
        s.sort(key=lambda p: p["fecha"])
    return dict(sorted(series.items()))


def valor_hace(serie, horas, clave="cpg"):
    limite = serie[-1]["fecha"] - timedelta(hours=horas)
    previas = [p for p in serie if p["fecha"] <= limite]
    return previas[-1][clave] if previas else None


def dec(v, n=2):
    return f"{v:.{n}f}".replace(".", ",")


def miles(v):
    return f"{v:,.0f}".replace(",", ".")


def pct(nuevo, viejo):
    if viejo is None or viejo == 0:
        return "—"
    v = (nuevo - viejo) / viejo * 100
    if abs(v) < 0.05:
        return "= 0 %"
    return ("+" if v > 0 else "−") + dec(abs(v), 1) + " %"


def analizar_serie(serie, umbral):
    act = serie[-1]
    cpgs = [p["cpg"] for p in serie]
    minimo = min(serie, key=lambda p: p["cpg"])
    maximo = max(serie, key=lambda p: p["cpg"])
    rango = maximo["cpg"] - minimo["cpg"]
    posicion = (act["cpg"] - minimo["cpg"]) / rango * 100 if rango else None

    senales = []
    if umbral is not None and act["cpg"] <= umbral:
        senales.append(("allin", f"🚨 CPG ≤ {dec(umbral)} (all in)"))
    if len(serie) >= 2 and act["cpg"] < min(cpgs[:-1]):
        senales.append(("min", "🟢 nuevo mínimo histórico"))
    elif len(serie) >= 2 and act["cpg"] > max(cpgs[:-1]):
        senales.append(("max", "🔴 nuevo máximo histórico"))
    if posicion is not None and len(serie) >= 10:
        if posicion <= 20:
            senales.append(("baja", "🔵 zona baja (≤ 20 %)"))
        elif posicion >= 80:
            senales.append(("alta", "🟠 zona alta (≥ 80 %)"))

    return {
        "act": act,
        "ant": serie[-2]["cpg"] if len(serie) >= 2 else None,
        "h24": valor_hace(serie, 24),
        "d7": valor_hace(serie, 24 * 7),
        "min": minimo,
        "max": maximo,
        "posicion": posicion,
        "senales": senales,
    }


def serie_indice(series, cesta):
    por_fecha = {}
    for media in cesta:
        for p in series.get(media, []):
            if p["cpg"] > 0:
                por_fecha.setdefault(p["fecha"], []).append(p["cpg"])
    minimo = max(1, len(cesta) - 2)
    return [
        {"fecha": f, "cpg": round(sum(v) / len(v), 4), "n": len(v)}
        for f, v in sorted(por_fecha.items())
        if len(v) >= minimo
    ]


def generar_informe(filas_futbin, cfg):
    plat = cfg["plataforma_defecto"]
    series = series_futbin(filas_futbin, plat)
    if not series:
        return "# Medias FC 27 · FUTBIN CPG\n\nTodavía no hay datos guardados.\n"

    ultima = max(s[-1]["fecha"] for s in series.values())
    n_capturas = len({p["fecha"] for s in series.values() for p in s})
    lineas = [
        f"# Medias FC 27 · FUTBIN CPG ({plat})",
        "",
        f"Última captura: **{ultima:%d/%m/%Y %H:%M}** · capturas: **{n_capturas}** · Horario: **cada {cfg['intervalo_horas']} h desde las {cfg['hora_inicio']}**.",
        "",
        "Fuente: `https://www.futbin.com/27/squad-building-challenges/cheapest-item-score` · CPG = *coins per gem*.",
        "",
    ]

    indice = serie_indice(series, cfg["cesta_indice"])
    if indice:
        a = analizar_serie(indice, None)
        base = indice[0]["cpg"]
        lineas += [
            "## Índice del fodder",
            "",
            f"CPG medio de las medias {', '.join(map(str, cfg['cesta_indice']))}:",
            "",
            f"- **Ahora:** {dec(a['act']['cpg'])} CPG · base 100: **{dec(a['act']['cpg'] / base * 100, 1)}**",
            f"- **Cambio:** vs anterior {pct(a['act']['cpg'], a['ant'])} · 24 h {pct(a['act']['cpg'], a['h24'])} · 7 d {pct(a['act']['cpg'], a['d7'])}",
            f"- **Mínimo:** {dec(a['min']['cpg'])} ({a['min']['fecha']:%d/%m %H:%M}) · **Máximo:** {dec(a['max']['cpg'])} ({a['max']['fecha']:%d/%m %H:%M})",
            "",
        ]

    lineas += [
        "## Medias",
        "",
        "| Media | Carta | Precio | Jugadores | Item Score | CPG | vs anterior | vs 24 h | Mín. CPG | Máx. CPG | Señal |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    todas = []
    for media, serie in series.items():
        umbral = cfg["alertas_por_media"].get(str(media), cfg["alerta_cpg"])
        a = analizar_serie(serie, umbral)
        todas.append((media, a))
        lineas.append(
            f"| {media} | {a['act']['etiqueta']} | {miles(a['act']['precio'])} | {a['act']['jugadores']} "
            f"| {miles(a['act']['item_score'])} | **{dec(a['act']['cpg'])}** "
            f"| {pct(a['act']['cpg'], a['ant'])} | {pct(a['act']['cpg'], a['h24'])} "
            f"| {dec(a['min']['cpg'])} | {dec(a['max']['cpg'])} | {' · '.join(x for _, x in a['senales']) or '—'} |"
        )

    mejor = min(todas, key=lambda t: t[1]["act"]["cpg"])
    lineas += [
        "",
        "## Resumen",
        f"- **Media más rentable ahora:** {mejor[0]} ({mejor[1]['act']['etiqueta']}), a **{dec(mejor[1]['act']['cpg'])} CPG** ({miles(mejor[1]['act']['precio'])} monedas).",
    ]
    return "\n".join(lineas) + "\n"


# ---------- 4. Panel visual ----------

def generar_panel(filas_futbin, cfg):
    if not PLANTILLA.exists():
        log("Aviso: falta plantilla_panel.html, no se pudo generar el panel.")
        return
    cartas_local = AQUI / "assets" / "img" / "cartas"
    if cartas_local.exists():
        cartas_dir = cartas_local
        prefijo_cartas = "assets/img/cartas"
    else:
        cartas_dir = RAIZ / "img" / "cartas"
        prefijo_cartas = "../img/cartas"

    cartas = {}
    if cartas_dir.exists():
        for f in sorted(cartas_dir.glob("*")):
            if f.suffix.lower() in (".webp", ".png", ".jpg", ".jpeg") and f.stem.isdigit():
                cartas[f.stem] = f"{prefijo_cartas}/{f.name}"

    logo_data = ""
    logo_path = AQUI / "assets" / "img" / "logo.webp"
    if not logo_path.exists():
        logo_path = RAIZ / "img" / "logo.webp"
    if logo_path.exists():
        b64 = base64.b64encode(logo_path.read_bytes()).decode("ascii")
        logo_data = f"data:image/webp;base64,{b64}"

    datos = {
        "generado": datetime.now().strftime(FMT),
        "horario": f"Cada {cfg['intervalo_horas']} h desde las {cfg['hora_inicio']} (nube 24/7)",
        "logo_data": logo_data,
        "config": {
            "alerta_cpg": cfg["alerta_cpg"],
            "alertas_por_media": cfg["alertas_por_media"],
            "cesta_indice": cfg["cesta_indice"],
        },
        "cartas": cartas,
        "eventos": leer_eventos(),
        "futbin": [
            [
                r["fecha"],
                r["plataforma"],
                int(r["media"]),
                r["tipo"],
                int(r["precio"]),
                int(r.get("jugadores") or 0),
                int(r.get("item_score") or 0),
                float(r["cpg"]),
            ]
            for r in filas_futbin
        ],
    }
    js = json.dumps(datos, ensure_ascii=False).replace("<", "\\u003c")
    contenido = PLANTILLA.read_text(encoding="utf-8").replace("/*__DATOS__*/null", js)
    PANEL.write_text(contenido, encoding="utf-8")
    INDEX.write_text(contenido, encoding="utf-8")


# ---------- 5. Horario cada 8 horas desde las 19:00 ----------

def ultima_franja(ahora, hora_inicio="19:00", intervalo_horas=8):
    """Devuelve la última hora programada (03:00, 11:00 o 19:00) anterior o igual a 'ahora'."""
    hh, mm = map(int, hora_inicio.split(":"))
    ancla = ahora.replace(hour=hh, minute=mm, second=0, microsecond=0)
    while ancla > ahora:
        ancla -= timedelta(hours=intervalo_horas)
    while ancla + timedelta(hours=intervalo_horas) <= ahora:
        ancla += timedelta(hours=intervalo_horas)
    return ancla


def necesita_captura(cfg, ahora=None):
    """True si todavía no hay captura desde la última franja (03:00 / 11:00 / 19:00)."""
    ahora = ahora or datetime.now()
    franja = ultima_franja(ahora, cfg["hora_inicio"], cfg["intervalo_horas"])
    filas = leer_csv(HIST_FUTBIN)
    if not filas:
        return True
    ultima_fecha = max(datetime.strptime(r["fecha"], FMT) for r in filas)
    return ultima_fecha < franja
def proxima_ejecucion(ahora, hora_inicio="19:00", intervalo_horas=8):
    return ultima_franja(ahora, hora_inicio, intervalo_horas) + timedelta(hours=intervalo_horas)


def publicar_en_github(fecha_str):
    """Hace commit y push automático de los datos y el panel web a GitHub."""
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

    archivos = ["datos/historico_futbin_cpg.csv", "informe_futgg.md", "index.html", "panel_futgg.html"]
    r_add = run_git("add", *archivos)
    if r_add.returncode != 0:
        log(f"Aviso git add: {r_add.stderr.strip()}")
        return

    r_diff = run_git("diff", "--cached", "--quiet")
    if r_diff.returncode == 0:
        log("GitHub: sin cambios nuevos que subir.")
        return

    r_commit = run_git("commit", "-m", f"Captura automática {fecha_str}")
    if r_commit.returncode != 0:
        log(f"Aviso git commit: {r_commit.stderr.strip()}")
        return

    r_push = run_git("push", "origin", "main")
    if r_push.returncode == 0:
        log("GitHub Pages actualizado automáticamente (git push OK).")
    else:
        log(f"Aviso git push: {r_push.stderr.strip()}")


def ejecutar_captura(cfg, subir_github=True, fuente="auto"):
    fecha_str = datetime.now().strftime(FMT)
    nuevas_fb = []
    fuente_usada = ""

    if fuente in ("auto", "futbin"):
        try:
            log(f"Conectando a FUTBIN ({cfg['url_futbin']}) ...")
            html_fb = descargar_html(cfg["url_futbin"], reintentos=2)
            nuevas_fb = extraer_futbin(html_fb, fecha_str)
            fuente_usada = "FUTBIN"
        except Exception as exc:
            if fuente == "futbin":
                raise
            log(f"FUTBIN no disponible ({exc}). Cambiando a fut.gg (solo oro, mediana Top 5)...")

    if not nuevas_fb and fuente in ("auto", "futgg"):
        log(f"Conectando a fut.gg ({cfg['url_futgg']}) ...")
        html_gg = descargar_html(cfg["url_futgg"], reintentos=3)
        nuevas_fb = extraer_futgg_oro(html_gg, cfg, fecha_str)
        fuente_usada = "fut.gg"

    if not nuevas_fb:
        raise ValueError("No se extrajo ninguna fila ni de FUTBIN ni de fut.gg.")

    todas_fb, agr_fb = guardar_futbin(nuevas_fb)

    con_fb = [r for r in nuevas_fb if r["plataforma"] == cfg["plataforma_defecto"] and es_oro(r.get("tipo"))]
    resumen = ", ".join(
        f"{m}:{miles(int(min([r for r in con_fb if int(r['media']) == m], key=lambda x: float(x['cpg']))['precio']))}"
        for m in sorted({int(r["media"]) for r in con_fb})
    )
    log(f"{fuente_usada} OK ({agr_fb} filas nuevas) -> {resumen}")

    INFORME.write_text(generar_informe(todas_fb, cfg), encoding="utf-8")
    generar_panel(todas_fb, cfg)
    log("Informe y panel actualizados.")
    if subir_github:
        try:
            publicar_en_github(fecha_str)
        except Exception as exc:
            log(f"Aviso al subir a GitHub: {exc}")


def main():
    parser = argparse.ArgumentParser(description="Capturador de medias cada 8 horas (FUTBIN / fut.gg solo oro).")
    parser.add_argument("--bucle", action="store_true", help="Quedarse abierto capturando cada 8 h desde las 19:00")
    parser.add_argument("--solo-panel", action="store_true", help="Regenerar informe y panel sin descargar")
    parser.add_argument("--sin-inicial", action="store_true", help="En modo --bucle, esperar a la próxima hora sin capturar al arrancar")
    parser.add_argument("--sin-push", action="store_true", help="No subir automáticamente a GitHub")
    parser.add_argument("--si-toca", action="store_true", help="Capturar solo si falta la captura de la franja actual (03:00/11:00/19:00)")
    parser.add_argument("--fuente", choices=["auto", "futbin", "futgg"], default="auto", help="Fuente de datos: auto, futbin o futgg")
    parser.add_argument("--evento", nargs=3, metavar=("FECHA", "TIPO", "TITULO"), help="Añadir evento al diario")
    args = parser.parse_args()

    cfg = cargar_config()

    if args.si_toca and not necesita_captura(cfg):
        log("Franja actual ya cubierta; no hace falta capturar de nuevo.")
        return

    if args.evento:
        fecha_ev, tipo_ev, titulo_ev = args.evento
        agregar_evento(fecha_ev, tipo_ev, titulo_ev)
        todas_fb = leer_csv(HIST_FUTBIN)
        generar_panel(todas_fb, cfg)
        log(f"Evento añadido al diario: [{tipo_ev}] {fecha_ev} - {titulo_ev}")
        return

    if args.solo_panel:
        todas_fb = leer_csv(HIST_FUTBIN)
        INFORME.write_text(generar_informe(todas_fb, cfg), encoding="utf-8")
        generar_panel(todas_fb, cfg)
        log("Informe y panel regenerados desde el histórico.")
        return

    subir = not args.sin_push
    if not args.bucle:
        ejecutar_captura(cfg, subir_github=subir, fuente=args.fuente)
        return

    log(f"Modo automático iniciado: cada {cfg['intervalo_horas']} h desde las {cfg['hora_inicio']} (Ctrl+C para detener).")
    if not args.sin_inicial:
        try:
            ejecutar_captura(cfg, subir_github=subir, fuente=args.fuente)
        except Exception as exc:
            log(f"Error en captura inicial: {exc}")

    while True:
        objetivo = proxima_ejecucion(datetime.now(), cfg["hora_inicio"], cfg["intervalo_horas"])
        espera = (objetivo - datetime.now()).total_seconds()
        log(f"Próxima captura programada: {objetivo.strftime('%d/%m/%Y %H:%M')} (en {espera / 3600:.2f} h)")
        while True:
            restante = (objetivo - datetime.now()).total_seconds()
            if restante <= 0:
                break
            time.sleep(min(restante, 30))
        try:
            ejecutar_captura(cfg, subir_github=subir, fuente=args.fuente)
        except Exception as exc:
            log(f"Error en captura programada: {exc}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        log("Detenido por el usuario.")
    except Exception as err:
        log(f"ERROR FATAL: {err}")
        sys.exit(1)
