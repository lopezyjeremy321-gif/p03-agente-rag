"""SEO y cabeceras de seguridad para la carpeta publicada en Vercel.

Uso: python scripts/seo_publicacion.py seo/publicacion.json
Lee la configuración (carpeta publicada, URL de producción, textos por página y CSP) y deja en la carpeta:
title/description, canonical, Open Graph, twitter:card, JSON-LD (WebPage + BreadcrumbList, publisher Jeiperd Solutions),
preguntas frecuentes visibles (<details>) + FAQPage desde seo/faq.json, favicon, enlace en el pie, página 404 propia,
robots.txt (bots de buscadores e IA + Content Signals), sitemap.xml con <lastmod>, llms.txt, archivos de verificación
de Google e IndexNow y las cabeceras de seguridad en vercel.json (fusionadas con lo que ya hubiera).
Idempotente: se puede ejecutar después de cada build. Sin estilos ni scripts en línea (CSP).
"""
from __future__ import annotations

import base64
import datetime
import hashlib
import html
import json
import re
import sys
from pathlib import Path

ORG = {"@type": "Organization", "name": "Jeiperd Solutions", "url": "https://jeiperd-servicios.vercel.app/"}
AUTOR = {"@type": "Person", "name": "Jeremy López", "url": "https://jeiperd-servicios.vercel.app/"}
GOOGLE_VERIF = "google894f9d2bb0749bda.html"
INDEXNOW_KEY = "82a7a7e989141bcb33c8e323d47e9f6c"  # gitleaks:allow (clave pública de IndexNow: se sirve a propósito)
MARCA_LD = "seo-jsonld"
MARCA_GEN = "<!-- generada por scripts/seo_publicacion.py -->"
ANALYTICS = "/_vercel/insights/script.js"  # Vercel Web Analytics: sin cookies ni datos personales
WHATSAPP = "https://wa.me/18094058523"
CORREO = "jeremy@jeiperdservices.com"
TERCEROS_DEF = ("Los vídeos, tipografías, librerías y demás material de terceros que aparezcan mantienen su propia licencia, "
                "indicada en la página o en el repositorio.")
TERMINOS = [
    ("Quién opera este sitio", "Jeiperd Solutions, de Jeremy López, en la República Dominicana. Al usar el sitio aceptas estos términos."),
    ("Qué es este sitio", "Una demostración de portafolio. Los negocios, productos, precios y datos de ejemplo son ficticios o de demostración "
                          "salvo que la página diga lo contrario, y no son una oferta comercial."),
    ("Servicios", "Si quieres algo parecido para tu negocio, el alcance, el plazo y el precio se acuerdan antes en una propuesta escrita. "
                  "Si la página y la propuesta no coinciden, vale la propuesta."),
    ("Sin promesa de resultados", "No prometemos posiciones en buscadores, ingresos, ausencia total de fallos ni cumplimiento de ninguna ley. "
                                  "Nada de este sitio es asesoría legal, fiscal ni financiera."),
    ("Propiedad", "El código propio del proyecto se publica con la licencia que indica su repositorio. Las herramientas, plantillas y "
                  "métodos de Jeiperd Solutions siguen siendo suyos."),
    ("Límite de responsabilidad", "El sitio se ofrece tal cual. En la medida que lo permita la ley, no respondemos de daños indirectos "
                                  "derivados de su uso."),
    ("Enlaces de terceros", "Los enlaces a otros sitios se dan como referencia. Esos sitios tienen sus propias condiciones y no los controlamos."),
    ("Ley aplicable y cambios", "Estos términos se rigen por las leyes de la República Dominicana y pueden actualizarse; la fecha de abajo "
                                "indica la última versión."),
]
HOY = datetime.date.today().isoformat()
BOTS = ["Googlebot", "Bingbot", "GPTBot", "OAI-SearchBot", "ChatGPT-User", "ClaudeBot", "Claude-SearchBot",
        "PerplexityBot", "Google-Extended", "Applebot-Extended"]
CONTENT_SIGNAL = "search=yes, ai-input=yes, ai-train=yes"
FAQ_CSS = """.seo-faq h2{margin-bottom:.75em}
.seo-faq details{border-top:1px solid rgba(128,128,128,.35);padding:.55em 0}
.seo-faq details:last-of-type{border-bottom:1px solid rgba(128,128,128,.35)}
.seo-faq summary{cursor:pointer;font-weight:700;min-height:24px}
.seo-faq details p{margin:.45em 0 .2em;max-width:70ch}
.seo-simple{padding-block:2rem 1rem}
.seo-simple p{max-width:70ch}
.seo-simple-pie{padding:1rem clamp(1rem,4vw,4rem) 2rem}
"""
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


def _faq(doc: str, preguntas: list, cfg: dict) -> str:
    """Sección de preguntas frecuentes visible (<details>/<summary>, sin estilos en línea) + JSON-LD FAQPage.
    Adaptada de _seo_post._faq: se inserta antes de cfg["faq_antes"] (por defecto </main>) con las clases del sitio."""
    doc = re.sub(r"<!--seo-faq-->.*?<!--/seo-faq-->\n?", "", doc, flags=re.S)
    doc = re.sub(r'<script type="application/ld\+json" id="seo-faq">.*?</script>\n?', "", doc, flags=re.S)
    if not preguntas:
        return doc
    cuerpo = "".join(f'<details class="seo-q"><summary>{html.escape(p["q"], quote=False)}</summary><p>{html.escape(p["a"], quote=False)}</p></details>\n'
                     for p in preguntas)
    clases = " ".join(c for c in ("seo-faq", cfg.get("faq_seccion", "")) if c)
    dentro_a = f'<div class="{cfg["faq_contenedor"]}">' if cfg.get("faq_contenedor") else ""
    dentro_c = "</div>" if dentro_a else ""
    if cfg.get("faq_plegable"):  # apps a pantalla completa (p. ej. Expo): toda la lista dentro de un <details> en el pie
        seccion = (f'<!--seo-faq--><section class="{clases}" id="preguntas" aria-labelledby="seo-faq-t">{dentro_a}\n'
                   f'<details class="seo-faq-todo"><summary><h2 id="seo-faq-t">Preguntas frecuentes</h2></summary>\n{cuerpo}</details>'
                   f'{dentro_c}</section><!--/seo-faq-->\n')
    else:
        seccion = (f'<!--seo-faq--><section class="{clases}" id="preguntas" aria-labelledby="seo-faq-t">{dentro_a}\n'
                   f'<h2 id="seo-faq-t">Preguntas frecuentes</h2>\n{cuerpo}{dentro_c}</section><!--/seo-faq-->\n')
    antes = cfg.get("faq_antes", "</main>")
    i = doc.rfind(antes)
    if i < 0:
        i = doc.rfind("<footer") if "<footer" in doc else doc.rfind("</body>")
    doc = doc[:i] + seccion + doc[i:]
    ld = json.dumps({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": p["q"], "acceptedAnswer": {"@type": "Answer", "text": p["a"]}} for p in preguntas]},
        ensure_ascii=False).replace("</", "<\\/")
    doc = doc.replace("</head>", f'<script type="application/ld+json" id="seo-faq">{ld}</script>\n</head>', 1)
    if 'href="/seo-faq.css"' not in doc:
        doc = doc.replace("</head>", '<link rel="stylesheet" href="/seo-faq.css">\n</head>', 1)
    return doc


def pagina(doc: str, cfg: dict, ruta: str, p: dict, faqs: dict | None = None) -> str:
    url = cfg["url"].rstrip("/") + ruta
    for viejo, nuevo in p.get("reemplazos", []):  # arreglos puntuales sobre HTML generado (p. ej. lang de Expo)
        doc = doc.replace(viejo, nuevo)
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
    # JSON-LD (se regenera siempre): WebPage + BreadcrumbList
    doc = re.sub(r'<script type="application/ld\+json" id="' + MARCA_LD + r'">.*?</script>\n?', "", doc, flags=re.S)
    inicio = cfg["url"].rstrip("/") + "/"
    migas = [{"@type": "ListItem", "position": 1, "name": cfg["nombre"], "item": inicio}]
    if ruta != "/":
        migas.append({"@type": "ListItem", "position": 2, "name": titulo, "item": url})
    grafo = [{"@type": p.get("tipo_ld", "WebPage"), "@id": url + "#pagina", "url": url, "name": titulo,
              "description": desc, "inLanguage": lang, "isPartOf": {"@type": "WebSite", "name": cfg["nombre"], "url": inicio},
              "primaryImageOfPage": imagen, "author": AUTOR, "publisher": ORG, "dateModified": HOY,
              "breadcrumb": {"@id": url + "#migas"}},
             {"@type": "BreadcrumbList", "@id": url + "#migas", "itemListElement": migas}]
    ld_txt = json.dumps({"@context": "https://schema.org", "@graph": grafo}, ensure_ascii=False).replace("</", "<\\/")
    doc = doc.replace("</head>", f'<script type="application/ld+json" id="{MARCA_LD}">{ld_txt}</script>\n</head>', 1)
    # preguntas frecuentes visibles + FAQPage (seo/faq.json)
    if faqs is not None:
        doc = _faq(doc, faqs.get(ruta, []), cfg)
    # analítica sin cookies (Vercel Web Analytics); no en páginas cuya CSP no admite scripts propios (p. ej. simuladores por hash)
    if cfg.get("analitica", True) and not p.get("sin_analitica") and ANALYTICS not in doc:
        doc = doc.replace("</head>", f'<script defer src="{ANALYTICS}"></script>\n</head>', 1)
    # pie: más servicios, contacto directo, privacidad y términos (se regenera siempre)
    if not p.get("sin_pie"):
        enlace = pie_html(lang)
        if 'class="seo-red"' in doc:
            doc = re.sub(r'<p class="seo-red">.*?</p>', lambda m: enlace, doc, count=1, flags=re.S)
        else:
            i = doc.rfind("</footer>")
            if i >= 0:
                doc = doc[:i] + enlace + "\n" + doc[i:]
            else:
                i = doc.rfind("</body>")
                doc = doc[:i] + f'<footer class="seo-red-pie">{enlace}</footer>\n' + doc[i:]
    return doc


def pie_html(lang: str = "es") -> str:
    if not lang.startswith("es"):
        return (f'<p class="seo-red"><a href="{ORG["url"]}">More services from Jeiperd Solutions</a> · '
                f'<a href="{WHATSAPP}" rel="noopener">WhatsApp</a> · <a href="mailto:{CORREO}">{CORREO}</a> · '
                f'<a href="/privacidad/">Privacy</a> · <a href="/terminos/">Terms</a></p>')
    return (f'<p class="seo-red"><a href="{ORG["url"]}es/">Más servicios de Jeiperd Solutions</a> · '
            f'<a href="{WHATSAPP}" rel="noopener">WhatsApp</a> · <a href="mailto:{CORREO}">{CORREO}</a> · '
            f'<a href="/privacidad/">Privacidad</a> · <a href="/terminos/">Términos</a></p>')


def pagina_simple(raiz: Path, cfg: dict, rel: str, titulo: str, cuerpo: str, robots: str = "noindex, follow"):
    """Página auxiliar (404, privacidad, términos) con las hojas de estilo de la portada, sin estilos ni scripts en línea.
    Solo se escribe si no existe o si la generó este script."""
    destino = raiz / rel
    if destino.exists() and MARCA_GEN not in destino.read_text(encoding="utf-8"):
        return
    portada = raiz / cfg["paginas"].get("/", next(iter(cfg["paginas"].values())))["archivo"]
    idx = portada.read_text(encoding="utf-8")
    hojas = "\n".join(re.sub(r'href="(?!/|https?:)', 'href="/', h) for h in re.findall(r'<link rel="stylesheet"[^>]*>', idx)
                      if "seo-faq.css" not in h)
    m = re.search(r'<link rel="icon"[^>]*>', idx)
    icono = re.sub(r'href="(?!/|https?:|data:)', 'href="/', m.group(0)) if m else ""
    clase = cfg.get("clase_simple", cfg.get("faq_contenedor", ""))
    dentro_a = f'<div class="{clase}">' if clase else ""
    dentro_c = "</div>" if clase else ""
    analitica = f'<script defer src="{ANALYTICS}"></script>\n' if cfg.get("analitica", True) else ""
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(f"""<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(titulo, quote=False)} · {html.escape(cfg['nombre'], quote=False)}</title><meta name="robots" content="{robots}">
{icono}
{hojas}
<link rel="stylesheet" href="/seo-faq.css">
{analitica}</head>
<body><main id="contenido" class="seo-simple">{dentro_a}
{cuerpo}
{dentro_c}</main>
<footer class="seo-red-pie seo-simple-pie">{pie_html()}</footer>
{MARCA_GEN}
</body></html>
""", encoding="utf-8", newline="\n")


def paginas_legales(raiz: Path, cfg: dict):
    """404 propia (Vercel sirve 404.html sola), privacidad y términos cortos con noindex, follow."""
    nombre = html.escape(cfg["nombre"], quote=False)
    inicio = f'<p><a href="/">Volver al inicio de {nombre}</a></p>'
    if cfg.get("pagina_404", True):
        pagina_simple(raiz, cfg, "404.html", "Página no encontrada",
                      f"<h1>Página no encontrada</h1>\n<p>La dirección que buscas no existe o cambió.</p>\n{inicio}", "noindex")
    an = ("Medimos visitas con Vercel Web Analytics: no usa cookies ni guarda datos personales; solo cuenta páginas vistas, "
          "país y tipo de dispositivo de forma agregada." if cfg.get("analitica", True) else "Este sitio no usa analítica.")
    datos = cfg.get("privacidad_datos", "Esta demostración no tiene formularios ni cuentas y no envía a ningún servidor lo que haces en la página.")
    priv = (f"<h1>Privacidad</h1>\n<p>Este sitio es una demostración de portafolio y no usa cookies. {html.escape(datos, quote=False)} {an}</p>\n"
            f"<p>El sitio está alojado en Vercel, que guarda registros técnicos del servidor (como la dirección IP) por seguridad. "
            f'Si escribes a <a href="mailto:{CORREO}">{CORREO}</a> o por WhatsApp, tus datos se usan solo para responderte '
            f"y puedes pedir que se borren en cualquier momento.</p>\n"
            f"<p>Responsable: Jeiperd Solutions (Jeremy López), República Dominicana.</p>\n{inicio}")
    pagina_simple(raiz, cfg, "privacidad/index.html", "Privacidad", priv)
    filas = TERMINOS + [("Contenido de terceros", cfg.get("terminos_terceros", TERCEROS_DEF))]
    term = "<h1>Términos de uso</h1>\n" + "".join(f"<h2>{html.escape(t, quote=False)}</h2>\n<p>{html.escape(x, quote=False)}</p>\n" for t, x in filas)
    term += f'<p>Dudas: <a href="mailto:{CORREO}">{CORREO}</a>. Actualizado el {HOY}.</p>\n{inicio}'
    pagina_simple(raiz, cfg, "terminos/index.html", "Términos de uso", term)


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


def robots(url: str) -> str:
    """Todo permitido: buscadores y asistentes de IA, con Content Signals (contentsignals.org) bajo User-agent: *."""
    grupos = [f"User-agent: *\nAllow: /\nContent-Signal: {CONTENT_SIGNAL}\n"]
    grupos += [f"User-agent: {b}\nAllow: /\n" for b in BOTS]
    return "\n".join(grupos) + f"\nSitemap: {url}/sitemap.xml\n"


def aplicar(cfg_path: Path):
    cfg_path = Path(cfg_path).resolve()
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    base = cfg_path.parent.parent if cfg_path.parent.name == "seo" else cfg_path.parent
    raiz = (base / cfg["raiz"]).resolve()
    url = cfg["url"].rstrip("/")
    faq_path = base / cfg.get("faq", "seo/faq.json")
    faqs = json.loads(faq_path.read_text(encoding="utf-8")) if faq_path.exists() else None
    # hoja propia de las preguntas frecuentes; también la usan 404, privacidad y términos
    (raiz / "seo-faq.css").write_text(FAQ_CSS + cfg.get("faq_css", ""), encoding="utf-8", newline="\n")
    hashes = {}
    for ruta, p in cfg["paginas"].items():
        f = raiz / p["archivo"]
        doc = f.read_text(encoding="utf-8")
        nuevo = pagina(doc, cfg, ruta, p, faqs)
        if nuevo != doc:
            f.write_text(nuevo, encoding="utf-8", newline="\n")
        hashes[ruta] = hashes_inline(nuevo)
    # páginas que no se tocan pero cuyos scripts en línea hay que permitir por hash (p. ej. un ejemplo de terceros)
    for ruta, archivo in cfg.get("hash_archivos", {}).items():
        hashes[ruta] = hashes_inline((raiz / archivo).read_text(encoding="utf-8"))
    # favicon propio si alguna página lo usa y no existe
    if not (raiz / "favicon.svg").exists() and any('href="/favicon.svg"' in (raiz / p["archivo"]).read_text(encoding="utf-8") for p in cfg["paginas"].values()):
        fav = cfg.get("favicon", {})
        (raiz / "favicon.svg").write_text(FAVICON.format(fondo=fav.get("fondo", "#1b1a18"), tinta=fav.get("tinta", "#ffffff"),
                                                         letra=fav.get("letra", cfg["nombre"][:1].upper())), encoding="utf-8", newline="\n")
    # CSS del enlace del pie (con "css_nuevo", la hoja se crea y se enlaza en cada página: p. ej. en un build de Expo)
    if cfg.get("css"):
        css = raiz / cfg["css"]
        if cfg.get("css_nuevo"):
            if not css.exists():
                css.write_text("", encoding="utf-8")
            for p in cfg["paginas"].values():
                f = raiz / p["archivo"]
                doc = f.read_text(encoding="utf-8")
                enlace = f'<link rel="stylesheet" href="/{cfg["css"]}">'
                if enlace not in doc:
                    f.write_text(doc.replace("</head>", enlace + "\n</head>", 1), encoding="utf-8", newline="\n")
        t = css.read_text(encoding="utf-8")
        if ".seo-red" not in t:
            regla = cfg.get("css_regla", ".seo-red{margin:1em 0 0;font-size:.875em}.seo-red a{color:inherit}")
            css.write_text(t.rstrip("\n") + "\n" + regla + "\n", encoding="utf-8", newline="\n")
    paginas_legales(raiz, cfg)
    # robots, sitemap, verificaciones, llms.txt
    (raiz / "robots.txt").write_text(robots(url), encoding="utf-8", newline="\n")
    locs = "".join(f"  <url><loc>{html.escape(url + r)}</loc><lastmod>{HOY}</lastmod></url>\n"
                   for r, p in cfg["paginas"].items() if not p.get("fuera_sitemap"))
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
