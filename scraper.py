import asyncio, json, re
from pathlib import Path
from bs4 import BeautifulSoup
from playwright.async_api import async_playwright

BASE  = "https://turismo.municipiosantarosa.gob.ar"
WB    = "https://web.archive.org/web/20250101120000"

SLUGS_SEED = [
    "gloria","los-jilgueros","valentina","la-paloma",
    "el-retiro-en-calamuchita","aimara","san-jose",
    "pajaro-loco","los-ferreyra","amigos-del-rio",
    "felices-los-cuatro","los-aguiluchos","sara-house",
    "la-paz","los-ciruelos","casita-de-mis-suenos",
    "sol-rio-y-luna","terrazas-de-nahuascat","hakuna-matata",
    "la-casita","aire-de-montana","cumelen","simpson",
    "rucalhuecalamuchita","alba-serrana-casa-de-montana",
    "quimei","horizonte-de-calamuchita","doble-t",
    "el-rincon-de-maximo","lourdes","casitas-del-algarrobo",
    "benvinguts","stone-hill","gaia-espacio-serrano",
    "vista-alta","kallari","san-jose-ii","la-paloma-2",
]

def slugify(t):
    t = t.lower().strip()
    for a,b in [("\xe1","a"),("\xe9","e"),("\xed","i"),("\xf3","o"),("\xfa","u"),("\xf1","n")]:
        t = t.replace(a,b)
    return re.sub(r"[^a-z0-9]+","-",t).strip("-")

def parse_servicios(tags):
    s = " ".join(t.lower() for t in tags)
    tipo = "otro"
    for k,v in [("apart caba","apart_cabanas"),("apart hotel","apart_hotel"),
                ("caba","cabanas"),("hotel","hotel"),("posada","posada"),
                ("casa de alquiler","casa_alquiler"),("camping","camping")]:
        if k in s: tipo=v; break
    estrellas = None
    for t in tags:
        m = re.search(r"(\d)\s*estrella", t.lower())
        if m: estrellas = int(m.group(1)); break
    return {
        "tipo_alojamiento": tipo, "estrellas": estrellas,
        "tiene_pileta":          "pileta" in s,
        "tiene_wifi":            "wifi" in s,
        "acepta_mascotas":       "mascota" in s,
        "tiene_estacionamiento": "estacionamiento" in s,
        "tiene_aire_acond":      "aire acondicionado" in s,
        "tiene_estac_techado":   "techado" in s,
        "tiene_juegos_inf":      "juegos" in s,
        "tiene_desayuno":        "desayuno" in s,
        "tiene_tv_cable":        "tv" in s or "cable" in s,
        "es_accesible":          "discapacidad" in s,
        "acepta_tarjeta":        "tarjeta" in s,
        "pileta_climatizada":    "climatizada" in s,
        "cerca_rio":             "cerca del rio" in s,
        "cerca_centro":          "cerca del centro" in s,
    }

def parse_html(html, url_original):
    soup = BeautifulSoup(html, "lxml")
    for el in soup.select("#wm-ipp-base, #wm-ipp, .wb-autocomplete-suggestions"):
        el.decompose()

    h1 = soup.select_one("h1.entry-title, h1.post-title, h1")
    nombre = h1.get_text(strip=True) if h1 else ""
    if not nombre or len(nombre) < 2: return None

    desc_el = soup.select_one(".entry-content p, .informacion p")
    descripcion = desc_el.get_text(strip=True) if desc_el else ""

    direccion = ""
    for el in soup.select("p, li"):
        t = el.get_text(strip=True)
        if any(k in t.lower() for k in ["av.","calle ","ruta ","km ","s/n","entre "]):
            if 8 < len(t) < 150 and not any(k in t.lower() for k in ["para","tiene","ofrece"]):
                direccion = t; break

    telefono = ""
    tl = soup.select_one("a[href^='tel:']")
    if tl: telefono = tl.get("href","").replace("tel:","").strip()
    if not telefono:
        for el in soup.select("p, li"):
            m = re.search(r"(\(0\d{2,4}\)\s*)?[\d][\d\s\-]{7,}", el.get_text())
            if m and len(m.group().strip()) >= 8:
                telefono = m.group().strip(); break

    email = ""
    ml = soup.select_one("a[href^='mailto:']")
    if ml: email = ml.get("href","").replace("mailto:","").strip()
    if not email:
        for el in soup.select("p, li"):
            m = re.search(r"[\w\.\-]+@[\w\.\-]+\.\w{2,}", el.get_text())
            if m: email = m.group().strip(); break

    website = ""
    for a in soup.select("a[href]"):
        h = a.get("href","")
        if h.startswith("http") and "municipiosantarosa" not in h and \
           "facebook" not in h and "instagram" not in h and \
           "web.archive" not in h and "wa.me" not in h:
            website = h; break

    ig = soup.select_one("a[href*='instagram.com']")
    instagram = ig.get("href","") if ig else ""
    fb = soup.select_one("a[href*='facebook.com']")
    facebook = fb.get("href","") if fb else ""
    wp = soup.select_one("a[href*='wa.me'], a[href*='whatsapp']")
    whatsapp = wp.get("href","") if wp else ""

    tags = []
    for sel in [".entry-footer a","a[rel='tag']",".cat-links a",".tags-links a"]:
        for a in soup.select(sel):
            t = a.get_text(strip=True)
            if t and t not in tags: tags.append(t)

    fotos = []
    for img in soup.select("article img, .entry-content img, .wp-post-image"):
        src = img.get("src","") or img.get("data-src","")
        if not src: continue
        if any(x in src for x in ["logo","icon","wayback","archive.org","spinner","toolbar"]): continue
        if src.startswith("/web/"): src = "https://web.archive.org" + src
        elif not src.startswith("http"): src = BASE + src
        fotos.append(src)
    fotos = list(dict.fromkeys(fotos))[:8]

    lat = lng = None
    for ifr in soup.select("iframe[src]"):
        m = re.search(r"q=(-?\d+\.?\d*),(-?\d+\.?\d*)", ifr.get("src",""))
        if not m: m = re.search(r"@(-?\d+\.?\d*),(-?\d+\.?\d*)", ifr.get("src",""))
        if m: lat,lng = float(m.group(1)),float(m.group(2)); break

    slug = url_original.rstrip("/").split("/")[-1]
    servicios = parse_servicios(tags)

    return {
        "nombre": nombre, "slug": slug, "slug_generado": slugify(nombre),
        "descripcion": descripcion, "ciudad": "Santa Rosa de Calamuchita",
        "provincia": "Cordoba", "direccion": direccion,
        "telefono": telefono, "email": email, "website": website,
        "instagram": instagram, "facebook": facebook, "whatsapp": whatsapp,
        "fotos": fotos, "latitud": lat, "longitud": lng,
        "habilitado_municipio": True, "activo": True,
        "verificado": False, "plan": "gratuito",
        "url_original": url_original, "tags_raw": tags, **servicios,
    }

async def get_slugs_cdx(page):
    print("  Consultando Wayback CDX API...")
    cdx_url = (
        "https://web.archive.org/cdx/search/cdx"
        "?url=turismo.municipiosantarosa.gob.ar/*"
        "&output=json&fl=original&filter=statuscode:200"
        "&collapse=urlkey&limit=1000"
    )
    try:
        await page.goto(cdx_url, wait_until="domcontentloaded", timeout=30000)
        await asyncio.sleep(3)
        raw = await page.inner_text("body")
        data = json.loads(raw)
        slugs = set()
        ignorar = {"feed","sitemap","wp-login","wp-admin","wp-json",
                   "busqueda-alojamiento","donde-dormir","sobre-nosotros",
                   "contacto","inicio","home","INFORMACION","page"}
        for row in data[1:]:
            url = row[0].replace("https://","").replace("http://","").rstrip("/")
            parts = url.split("/")
            if len(parts) == 2 and parts[1] and \
               not any(x in parts[1] for x in ["INFORMACI","page","wp-","?","#","."]) and \
               parts[1] not in ignorar:
                slugs.add(parts[1])
        print(f"  CDX encontro {len(slugs)} slugs unicos")
        return slugs
    except Exception as e:
        print(f"  CDX fallo: {e}")
        return set()

async def main():
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        ctx = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            locale="es-AR",
        )
        page = await ctx.new_page()

        print("=" * 58)
        print("  AlquilerSeguro -- Scraper via Wayback Machine")
        print("=" * 58)

        print("\n[1] Descubriendo slugs via CDX API...")
        slugs_cdx = await get_slugs_cdx(page)
        todos = sorted(set(SLUGS_SEED) | slugs_cdx)
        print(f"  Total a procesar: {len(todos)}")

        print(f"\n[2] Scrapeando {len(todos)} paginas...\n")
        results  = []
        saltados = []

        for i, slug in enumerate(todos, 1):
            url_orig = f"{BASE}/{slug}/"
            print(f"  ({i:3d}/{len(todos)}) {slug[:40]:<40}", end="  ", flush=True)
            ok = False
            for fecha in ["20250101120000","20241201120000","20240601120000","20231201120000"]:
                wb_url = f"https://web.archive.org/web/{fecha}/{url_orig}"
                try:
                    await page.goto(wb_url, wait_until="domcontentloaded", timeout=20000)
                    await asyncio.sleep(1.5)
                    html = await page.content()
                    if "Internal Server Error" in html or len(html) < 3000:
                        continue
                    data = parse_html(html, url_orig)
                    if data and data["nombre"]:
                        results.append(data)
                        tel  = "T:si" if data["telefono"] else "T:--"
                        mail = "M:si" if data["email"]    else "M:--"
                        print(f"OK  {tel} {mail}  {data['nombre'][:20]}")
                        ok = True
                        break
                except:
                    continue
            if not ok:
                print("sin captura")
                saltados.append(slug)

            if i % 8 == 0:
                print(f"\n  [pausa... {len(results)} ok hasta ahora]\n")
                await asyncio.sleep(4)

        await browser.close()

        out = Path("alojamientos.json")
        out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")

        print(f"\n{'='*58}")
        print(f"  LISTO: {len(results)} alojamientos -> alojamientos.json")
        print(f"  Sin captura: {len(saltados)}")
        print(f"{'='*58}")

        from collections import Counter
        print("\nPor tipo:")
        for t,c in Counter(r["tipo_alojamiento"] for r in results).most_common():
            print(f"  {t}: {c}")
        print(f"\nTelefono: {sum(1 for r in results if r['telefono'])}/{len(results)}")
        print(f"Email:    {sum(1 for r in results if r['email'])}/{len(results)}")
        print(f"Pileta:   {sum(1 for r in results if r['tiene_pileta'])}/{len(results)}")
        print(f"Wifi:     {sum(1 for r in results if r['tiene_wifi'])}/{len(results)}")

asyncio.run(main())
