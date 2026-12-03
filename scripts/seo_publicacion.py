"""SEO y cabeceras de seguridad para la carpeta publicada en Vercel.

Uso: python scripts/seo_publicacion.py seo/publicacion.json
Lee la configuración (carpeta publicada, URL de producción, textos por página y CSP) y deja en la carpeta:
title/description, canonical, Open Graph, twitter:card, JSON-LD (WebPage + publisher Jeiperd Solutions),
favicon, enlace en el pie, robots.txt, sitemap.xml, llms.txt, archivos de verificación de Google e IndexNow
y las cabeceras de seguridad en vercel.json (fusionadas con lo que ya hubiera). Idempotente: se puede
ejecutar después de cada build.
"""
from __future__ import annotations

import base64
import hashlib
import html
import json
import re
import sys
from pathlib import Path

ORG = {"@type": "Organization", "name": "Jeiperd Solutions", "url": "https://jeiperd-servicios.vercel.app/"}
GOOGLE_VERIF = "google2cf860c57e9ffff8.html"
INDEXNOW_KEY = "82a7a7e989141bcb33c8e323d47e9f6c"  # gitleaks:allow (clave pública de IndexNow: se sirve a propósito)
MARCA_LD = "seo-jsonld"
FAVICON = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="7" fill="{fondo}"/>'
           '<text x="16" y="22" font-family="Arial,Helvetica,sans-serif" font-size="17" font-weight="700" '
           'text-anchor="middle" fill="{tinta}">{letra}</text></svg>\n')
BASE_HEADERS = {
    "Strict-Transport-Security": "max-age=63072000",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
    "X-Frame-Options": "DENY",
}


def _esc(v: str) -> str:
    return html.escape(v, quote=True)


def _poner_meta(doc: str, atributo: str, clave: str, valor: str) -> str:
    """Cambia el content de <meta name|property=clave> o lo añade antes de </head>."""
    etiqueta = f'<meta {atributo}="{clave}" content="{_esc(valor)}">'
    pat = re.compile(r'<meta\s+(?:name|property)="' + re.escape(clave) + r'"\s+content="[^"]*"\s*/?>|'
                     r'<meta\s+content="[^"]*"\s+(?:name|property)="' + re.escape(clave) + r'"\s*/?>', re.I)
    if pat.search(doc):
        return pat.sub(lambda m: etiqueta, doc, count=1)
    return doc.replace("</head>", etiqueta + "\n</head>", 1)


def _poner_link(doc: str, rel: str, href: str, extra: str = "") -> str:
    etiqueta = f'<link rel="{rel}" href="{_esc(href)}"{extra}>'
    pat = re.compile(r'<link\s+[^>]*rel="' + re.escape(rel) + r'"[^>]*>', re.I)
    if pat.search(doc):
        return pat.sub(lambda m: etiqueta, doc, count=1)
    return doc.replace("</head>", etiqueta + "\n</head>", 1)


def sha256_csp(texto: str) -> str:
    return "'sha256-" + base64.b64encode(hashlib.sha256(texto.encode("utf-8")).digest()).decode() + "'"


def hashes_inline(doc: str) -> tuple[list[str], list[str]]:
    """Hashes CSP de los <script> y <style> en línea ejecutables (no JSON ni JSON-LD)."""
    scripts, estilos = [], []
    for m in re.finditer(r"<script(\s[^>]*)?>(.*?)</script>", doc, re.S | re.I):
        attrs = m.group(1) or ""
        if "src=" in attrs:
            continue
        tipo = re.search(r'type="([^"]+)"', attrs)
        if tipo and tipo.group(1).lower() not in ("module", "text/javascript", "application/javascript"):
            continue
        scripts.append(sha256_csp(m.group(2)))
    for m in re.finditer(r"<style(\s[^>]*)?>(.*?)</style>", doc, re.S | re.I):
        estilos.append(sha256_csp(m.group(2)))
    return sorted(set(scripts)), sorted(set(estilos))


def pagina(doc: str, cfg: dict, ruta: str, p: dict) -> str:
    url = cfg["url"].rstrip("/") + ruta
    lang = (re.search(r'<html[^>]*\slang="([^"]+)"', doc, re.I) or [None, cfg.get("lang", "es")])[1]
    if not re.search(r'<html[^>]*\slang=', doc, re.I):
        doc = re.sub(r"<html", f'<html lang="{lang}"', doc, count=1, flags=re.I)
    if p.get("title"):
        doc = re.sub(r"<title>.*?</title>", lambda m: "<title>" + html.escape(p["title"], quote=False) + "</title>", doc, count=1, flags=re.S | re.I)
    titulo = html.unescape((re.search(r"<title>(.*?)</title>", doc, re.S | re.I) or [None, ""])[1].strip())
    if p.get("description"):
        doc = _poner_meta(doc, "name", "description", p["description"])
    m = re.search(r'<meta\s+name="description"\s+content="([^"]*)"', doc, re.I)
    desc = html.unescape(m.group(1)) if m else ""
    doc = _poner_link(doc, "canonical", url)
    imagen = cfg["url"].rstrip("/") + "/" + cfg.get("og_image", "og.png")
    for clave, valor in (("og:title", titulo), ("og:description", desc), ("og:url", url), ("og:type", "website"),
                         ("og:image", imagen), ("og:locale", "es_ES" if lang.startswith("es") else "en_US"),
                         ("og:site_name", cfg["nombre"])):
        doc = _poner_meta(doc, "property", clave, valor)
    doc = _poner_meta(doc, "name", "twitter:card", "summary_large_image")
    # favicon real (no el vacío data:,)
    icono = re.search(r'<link\s+[^>]*rel="(?:shortcut )?icon"[^>]*href="([^"]*)"', doc, re.I)
    if not icono or icono.group(1) in ("data:,", ""):
        doc = _poner_link(doc, "icon", "/favicon.svg", ' type="image/svg+xml"')
    # JSON-LD (se regenera siempre)
    doc = re.sub(r'<script type="application/ld\+json" id="' + MARCA_LD + r'">.*?</script>\n?', "", doc, flags=re.S)
    ld = {"@context": "https://schema.org", "@type": "WebPage", "@id": url + "#pagina", "url": url, "name": titulo,
          "description": desc, "inLanguage": lang, "isPartOf": {"@type": "WebSite", "name": cfg["nombre"], "url": cfg["url"].rstrip("/") + "/"},
          "primaryImageOfPage": imagen, "publisher": ORG}
    ld_txt = json.dumps(ld, ensure_ascii=False).replace("</", "<\\/")
    doc = doc.replace("</head>", f'<script type="application/ld+json" id="{MARCA_LD}">{ld_txt}</script>\n</head>', 1)
    # enlace discreto en el pie
    if not p.get("sin_pie") and 'class="seo-red"' not in doc:
        if lang.startswith("es"):
            enlace = f'<p class="seo-red"><a href="{ORG["url"]}es/">Más servicios de Jeiperd Solutions</a></p>'
        else:
            enlace = f'<p class="seo-red"><a href="{ORG["url"]}">More services from Jeiperd Solutions</a></p>'
        i = doc.rfind("</footer>")
        if i >= 0:
            doc = doc[:i] + enlace + "\n" + doc[i:]
        else:
            i = doc.rfind("</body>")
            doc = doc[:i] + f'<footer class="seo-red-pie">{enlace}</footer>\n' + doc[i:]
    return doc


def vercel_json(raiz: Path, cfg: dict, hashes: dict[str, tuple[list[str], list[str]]]):
    """Fusiona las cabeceras en vercel.json sin tocar el resto de claves ni otras reglas."""
    vj = raiz / "vercel.json"
    datos = json.loads(vj.read_text(encoding="utf-8")) if vj.exists() else {}
    reglas = datos.setdefault("headers", [])
    for regla_cfg in cfg["cabeceras"]:
        fuente = regla_cfg["source"]
        valores = dict(BASE_HEADERS) if regla_cfg.get("base", True) else {}
        valores.update(regla_cfg.get("headers", {}))
        if "csp" in regla_cfg:
            csp = regla_cfg["csp"]
            grupo = regla_cfg.get("hash_de")  # rutas cuyos scripts/estilos en línea se permiten por hash
            if grupo:
                sc = sorted({h for r in grupo for h in hashes.get(r, ([], []))[0]})
                st = sorted({h for r in grupo for h in hashes.get(r, ([], []))[1]})
                csp = csp.replace("{SCRIPT_HASHES}", " ".join(sc)).replace("{STYLE_HASHES}", " ".join(st))
            valores["Content-Security-Policy"] = re.sub(r"\s+", " ", csp).replace(" ;", ";").strip()
        for quitar in regla_cfg.get("quitar", []):
            valores[quitar] = None
        regla = next((r for r in reglas if r.get("source") == fuente), None)
        if regla is None:
            regla = {"source": fuente, "headers": []}
            reglas.insert(regla_cfg.get("posicion", len(reglas)), regla)
        lista = regla["headers"]
        for clave, valor in valores.items():
            existente = next((h for h in lista if h["key"].lower() == clave.lower()), None)
            if valor is None:
                if existente:
                    lista.remove(existente)
            elif existente:
                existente["value"] = valor
            else:
                lista.append({"key": clave, "value": valor})
    vj.write_text(json.dumps(datos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def aplicar(cfg_path: Path):
    cfg_path = Path(cfg_path).resolve()
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    base = cfg_path.parent.parent if cfg_path.parent.name == "seo" else cfg_path.parent
    raiz = (base / cfg["raiz"]).resolve()
    url = cfg["url"].rstrip("/")
    hashes = {}
    for ruta, p in cfg["paginas"].items():
        f = raiz / p["archivo"]
        doc = f.read_text(encoding="utf-8")
        nuevo = pagina(doc, cfg, ruta, p)
        if nuevo != doc:
            f.write_text(nuevo, encoding="utf-8", newline="\n")
        hashes[ruta] = hashes_inline(nuevo)
    # favicon propio si alguna página lo usa y no existe
    if not (raiz / "favicon.svg").exists() and any('href="/favicon.svg"' in (raiz / p["archivo"]).read_text(encoding="utf-8") for p in cfg["paginas"].values()):
        fav = cfg.get("favicon", {})
        (raiz / "favicon.svg").write_text(FAVICON.format(fondo=fav.get("fondo", "#1b1a18"), tinta=fav.get("tinta", "#ffffff"),
                                                         letra=fav.get("letra", cfg["nombre"][:1].upper())), encoding="utf-8", newline="\n")
    # CSS del enlace del pie
    if cfg.get("css"):
        css = raiz / cfg["css"]
        t = css.read_text(encoding="utf-8")
        if ".seo-red" not in t:
            regla = cfg.get("css_regla", ".seo-red{margin:1em 0 0;font-size:.875em}.seo-red a{color:inherit}")
            css.write_text(t.rstrip("\n") + "\n" + regla + "\n", encoding="utf-8", newline="\n")
    # robots, sitemap, verificaciones, llms.txt
    (raiz / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {url}/sitemap.xml\n", encoding="utf-8", newline="\n")
    locs = "".join(f"  <url><loc>{html.escape(url + r)}</loc></url>\n" for r, p in cfg["paginas"].items() if not p.get("fuera_sitemap"))
    (raiz / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                                      + locs + "</urlset>\n", encoding="utf-8", newline="\n")
    (raiz / GOOGLE_VERIF).write_text(f"google-site-verification: {GOOGLE_VERIF}", encoding="utf-8", newline="\n")
    (raiz / f"{INDEXNOW_KEY}.txt").write_text(INDEXNOW_KEY, encoding="utf-8", newline="\n")
    lineas = []
    for ruta, p in cfg["paginas"].items():
        if p.get("fuera_sitemap"):
            continue
        doc = (raiz / p["archivo"]).read_text(encoding="utf-8")
        t = html.unescape((re.search(r"<title>(.*?)</title>", doc, re.S | re.I) or [None, ruta])[1].strip())
        d = re.search(r'<meta\s+name="description"\s+content="([^"]*)"', doc, re.I)
        lineas.append(f"- [{t}]({url}{ruta}): {html.unescape(d.group(1)) if d else ''}")
    (raiz / "llms.txt").write_text(f"# {cfg['nombre']}\n\n> {cfg['resumen']}\n\n## Páginas\n" + "\n".join(lineas)
                                   + f"\n\n## Más\n- Hecho por Jeiperd Solutions. Todos los servicios y casos: {ORG['url']}all-services/\n",
                                   encoding="utf-8", newline="\n")
    vercel_json(raiz, cfg, hashes)
    return hashes


if __name__ == "__main__":
    for arg in sys.argv[1:] or ["seo/publicacion.json"]:
        h = aplicar(Path(arg))
        print(arg, "ok:", ", ".join(f"{r} ({len(s)} scripts, {len(e)} estilos en línea)" for r, (s, e) in h.items()))
