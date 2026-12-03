"""Stáhne denní menu restaurací a uloží data/menu.json. Spouští ho GitHub Actions."""
import json, re, sys, unicodedata, datetime as dt
from pathlib import Path

try:
    import requests
    from bs4 import BeautifulSoup
except ImportError:
    sys.exit("Chybí knihovny: pip install requests beautifulsoup4")

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

RESTAURACE = [
    {"id": "sodexo", "nazev": "Khlasickej Green", "url": "https://johnson-johnson.portal.sodexo.cz/jidelni-listek-na-cely-tyden",
     "parser": "sodexo_tyden", "zalozni_url": "https://johnson-johnson.portal.sodexo.cz/"},
    {"id": "automata", "nazev": "Automat Aviatica", "url": "https://automataviatica.cz/"},
    {"id": "abatis", "nazev": "Abatis", "url": "https://abatis.cz/restaurant/", "js": True},
    {"id": "waltrovka", "nazev": "Turnovská Pivnice Waltrovka", "url": "https://turnovskapivnice.cz/nase-podniky/waltrovka",
     "konec": ["budeme se tesit", "predkrmy"]},
]

# ---------------------------------------------------------------- pomocné
def bez_diakritiky(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c)).lower()

DNY = ["pondělí", "úterý", "středa", "čtvrtek", "pátek", "sobota", "neděle"]
DNY_N = [bez_diakritiky(d) for d in DNY]
RE_DEN = re.compile(r"(pondeli|utery|streda|ctvrtek|patek|sobota|nedele)\D{0,40}?(\d{1,2})\.\s*(\d{1,2})\.?(\s*(\d{4}))?")
RE_CENA = re.compile(r"(\d{2,4})\s*(?:,-|kč|kc|czk)", re.I)
RE_VAHA = re.compile(r"^\s*(\d{1,4}(?:[,.]\d+)?)\s*(g|ml|l|ks|cl)\b\.?", re.I)
RE_VAHA_CELA = re.compile(r"\d{1,4}(?:[,.]\d+)?\s*(g|ml|l|ks|cl)\.?", re.I)
RE_ALERG = re.compile(r"\(\s*(?:a\.?\s*)?\d{1,2}(?:\s*,\s*\d{1,2})*\s*\)|\balergeny?:?\s*[\d,\s]+$", re.I)
KATEGORIE = {
    "polevka": "Polévka", "menu": "Menu", "hlavni": "Hlavní jídlo", "specialita": "Specialita",
    "dezert": "Dezert", "heart": "Heart dish", "vegetarian": "Vegetariánské", "salat": "Salát",
}
CIZI_ZNAKY = set("ąęłńśźżäöüßő")
CESKE_ZNAKY = set("áčďéěíňóřšťúůýž")

def je_cesky(text: str) -> bool:
    t = text.lower()
    if any(c in CIZI_ZNAKY for c in t):
        return False
    return any(c in CESKE_ZNAKY for c in t)

def datum_z_hlavicky(m, dnes: dt.date) -> str:
    d, mes = int(m.group(2)), int(m.group(3))
    rok = int(m.group(5)) if m.group(5) else dnes.year
    try:
        datum = dt.date(rok, mes, d)
    except ValueError:
        return None
    if not m.group(5) and (datum - dnes).days > 180:      # přelom roku
        datum = datum.replace(year=rok - 1)
    return datum.isoformat()

# ---------------------------------------------------------------- stažení a převod na řádky
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
      "Accept-Language": "cs,en;q=0.8"}

def stahni(url: str) -> str:
    import time
    r = None
    for pokus in range(3):
        try:
            r = requests.get(url, headers=UA, timeout=25)
            r.raise_for_status()
            if len(r.content) > 500:
                break
        except Exception:
            if pokus == 2:
                raise
        time.sleep(3 + 4 * pokus)
    if r.content[:5] == b"%PDF-" or "pdf" in r.headers.get("Content-Type", ""):
        import io
        from pypdf import PdfReader
        text = "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(r.content)).pages)
        return "<html><body>" + "".join("<p>" + l.replace("&", "&amp;").replace("<", "&lt;") + "</p>"
                                        for l in text.splitlines()) + "</body></html>"
    if not r.encoding or r.encoding.lower() == "iso-8859-1":
        r.encoding = r.apparent_encoding
    return r.text

def stahni_js(url: str) -> str:
    """Otevře stránku v headless Chromiu (Playwright) a počká, až se objeví menu s cenami."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(extra_http_headers={"Accept-Language": "cs"})
        posledni = None
        for pokus in range(2):
            try:
                pg.goto(url, wait_until="domcontentloaded", timeout=45000)
                pg.wait_for_function(
                    "!document.body.innerText.includes('Načítám menu') && /\\d\\s*Kč/.test(document.body.innerText)",
                    timeout=30000)
                break
            except Exception as e:
                posledni = e
        pg.wait_for_timeout(1500)
        html = pg.content()
        b.close()
        if "Kč" not in html and posledni:
            text = re.sub(r"\s+", " ", BeautifulSoup(html, "html.parser").get_text(" "))[:300]
            raise RuntimeError(f"{posledni.__class__.__name__}; stránka ukazovala: {text!r}")
        return html

BLOKY = ["p", "li", "h1", "h2", "h3", "h4", "h5", "h6", "div", "section", "article",
         "header", "footer", "table", "tbody", "thead", "dt", "dd", "br", "ul", "ol"]

def html_na_radky(html: str):
    """Vrátí seznam řádků; řádky tabulek mají buňky oddělené ' | '."""
    soup = BeautifulSoup(html, "html.parser")
    for t in soup(["script", "style", "noscript", "svg", "nav", "form", "iframe"]):
        t.decompose()
    for td in soup.find_all(["td", "th"]):
        td.insert_after(" | ")
    for tag in soup.find_all(BLOKY + ["tr"]):
        tag.insert_before("\n")
        tag.insert_after("\n")
    text = soup.get_text().replace("\xa0", " ")
    radky = []
    for r in text.split("\n"):
        r = re.sub(r"[ \t]+", " ", r).strip(" |")
        r = re.sub(r"(\s*\|\s*)+", " | ", r)
        if r:
            radky.append(r)
    # sloučit řádek s cenou na samostatném řádku s předchozím textem
    out = []
    for r in radky:
        if out and re.fullmatch(r"\d[\d\s]*(?:kč|kc|,-|czk)\.?(\s*\(.*\))?", r.strip().lower()):
            out[-1] = out[-1] + " | " + r
        else:
            out.append(r)
    return out

# ---------------------------------------------------------------- rozpoznání jídel
def rozparsuj_radek(radek: str, kategorie: str):
    """Z řádku s cenou udělá jídlo, jinak None."""
    m = RE_CENA.search(radek.lower())
    if not m:
        return None
    cena = int(m.group(1))
    bunky = [b.strip() for b in radek.split(" | ") if b.strip()]
    kat = kategorie
    vaha = None
    nazev_kandidati = []
    for b in bunky:
        bn = bez_diakritiky(b)
        if RE_CENA.fullmatch(bn.replace(" ", "")) or re.fullmatch(r"\d{2,4}\s*(kc|,-|czk)\.?", bn):
            continue
        if RE_VAHA_CELA.fullmatch(bn.replace(" ", "")):
            vaha = b.replace(" ", "")
            continue
        k = next((v for key, v in KATEGORIE.items() if bn.startswith(key) and len(bn) < 25), None)
        if k:
            kat = k
            continue
        nazev_kandidati.append(b)
    if not nazev_kandidati:
        return None
    # u vícejazyčných řádků vezmi českou verzi
    nazev = next((n for n in nazev_kandidati if je_cesky(n) and len(n) > 6), None)
    if nazev is None:
        if any(je_cesky(n) for n in nazev_kandidati) or len(bunky) == 1:
            nazev = nazev_kandidati[0]
        else:
            return None
    # vyčistit název
    nazev = RE_CENA.sub("", nazev)
    nazev = re.sub(r"\s*[–—-]\s*$", "", nazev)
    nazev = re.sub(r"\s*[–—-]\s*(?=\()", " ", nazev)
    nazev = RE_ALERG.sub("", nazev)
    nazev = re.sub(r"(\s+\d{1,2}(\s*,\s*\d{1,2})*)\s*$", "", nazev)        # "… 1, 3, 7"
    md = re.match(r"\s*(dezert|desert|polévka|polevka|salát|salat)\s*:\s*", nazev, re.I)
    if md:
        kat = {"d": "Dezert", "p": "Polévka", "s": "Salát"}[bez_diakritiky(md.group(1))[0]]
        nazev = nazev[md.end():]
    mv = RE_VAHA.match(nazev)
    if mv:
        vaha = vaha or mv.group(0).strip().replace(" ", "")
        nazev = nazev[mv.end():]
    nazev = re.sub(r"^\s*(\d+[.)]|[A-Z]\))\s*", "", nazev)            # "1." nebo "A)"
    nazev = re.sub(r"^(menu\s*\d+|polévka|polevka)\s*[:|–-]\s*", "", nazev, flags=re.I)
    nazev = re.sub(r"\s+[–—-]\s*$|\s*[,:;|–—-]+\s*$", "", nazev).strip(" \"„“*")
    nazev = re.sub(r"\s{2,}", " ", nazev)
    if len(nazev) < 4 or not je_cesky(nazev) and not re.search(r"[a-z]{4}", nazev.lower()):
        return None
    nn = bez_diakritiky(nazev)
    if kat is None and re.search(r"polevk|vyvar|kulajd|bramborack|gulasov|krem\b|vyvar|bujon|bors", nn) and cena < 100:
        kat = "Polévka"
    return {"nazev": nazev, "cena": cena, "vaha": vaha, "kategorie": kat or "Hlavní jídlo"}

def predzpracuj(radky, konec=()):
    """Spojí rozdělené řádky: den + datum, váha + jídlo, český název + cizojazyčný řádek s cenou."""
    out = []
    for r in radky:
        rn = bez_diakritiky(r)
        if any(k in rn for k in konec) and out and any(RE_CENA.search(bez_diakritiky(x)) for x in out):
            break
        if out:
            pn = bez_diakritiky(out[-1])
            # "Pátek" + "4. 12."
            if pn.strip() in DNY_N and re.match(r"^\d{1,2}\.\s*\d{1,2}\.", rn):
                out[-1] = out[-1] + " " + r
                continue
            # samostatná váha "150g" + další řádek
            if RE_VAHA_CELA.fullmatch(pn.replace(" ", "")) and not RE_VAHA_CELA.fullmatch(rn.replace(" ", "")):
                out[-1] = out[-1] + " | " + r
                continue
            # český řádek bez ceny + cizí řádek s cenou
            if RE_CENA.search(rn) and not RE_CENA.search(pn):
                text = RE_CENA.sub("", r)
                if not je_cesky(text) and je_cesky(out[-1]) and not RE_DEN.search(pn) and len(out[-1]) > 8:
                    out[-1] = out[-1] + " | " + r
                    continue
        out.append(r)
    return out

def rozparsuj_radky(radky, dnes: dt.date, konec=()):
    """Vrací {iso_datum nebo 'bez_data': [jídla]}"""
    dny = {}
    aktualni = None
    kategorie = None
    for r in predzpracuj(radky, konec):
        rn = bez_diakritiky(r)
        mden = RE_DEN.search(rn)
        if mden and not RE_CENA.search(rn) and len(rn) < 120:
            iso = datum_z_hlavicky(mden, dnes)
            if iso:
                aktualni = iso
                kategorie = None
                dny.setdefault(aktualni, [])
                continue
        if not RE_CENA.search(rn) and len(rn) < 60:
            k = next((v for key, v in KATEGORIE.items() if rn.strip(" :").startswith(key)), None)
            if k:
                kategorie = k
                continue
        j = rozparsuj_radek(r, kategorie)
        if j:
            klic = aktualni or "bez_data"
            seznam = dny.setdefault(klic, [])
            if not any(x["nazev"] == j["nazev"] and x["cena"] == j["cena"] for x in seznam):
                seznam.append(j)
    return {k: v for k, v in dny.items() if v}

def rozparsuj_menu(html: str, dnes: dt.date, konec=()):
    return rozparsuj_radky(html_na_radky(html), dnes, konec)

def rozparsuj_sodexo_tyden(radky, dnes: dt.date):
    """Týdenní PDF Sodexo: dny jsou sloupce vedle sebe, každý řádek kategorie = 5 jídel oddělených cenou."""
    hlav = next((r for r in radky if "pro tyden" in bez_diakritiky(r)), None)
    if not hlav:
        return {}
    m = re.search(r"(\d{1,2})\.\s*(\d{1,2})\.\s*(\d{4})?\s*[–-]\s*(\d{1,2})\.\s*(\d{1,2})\.\s*(\d{4})", hlav)
    if not m:
        return {}
    rok2 = int(m.group(6))
    rok1 = int(m.group(3)) if m.group(3) else (rok2 - 1 if int(m.group(2)) > int(m.group(5)) else rok2)
    pondeli = dt.date(rok1, int(m.group(2)), int(m.group(1)))
    KAT = [("polevka", "Polévka"), ("menu 1", "Menu"), ("menu 2", "Menu"), ("heart dish", "Heart dish"),
           ("vegetarian", "Vegetariánské"), ("specialit", "Specialita"), ("dezert", "Dezert")]
    bloky = []
    for r in radky[radky.index(hlav) + 1:]:
        rn = bez_diakritiky(r)
        if rn.startswith("*") or "ceny jsou" in rn:
            break
        if re.fullmatch(r"(pondeli|utery|streda|ctvrtek|patek|\s)+", rn):
            continue
        # štítek kategorie začíná velkým písmenem ("Polévka …"), "polévka" uprostřed názvu ne
        k = next(((klic, nazev) for klic, nazev in KAT if rn.startswith(klic) and r[:1].isupper()), None)
        if k:
            bloky.append([k[1], r[len(k[0]):].strip()])
        elif bloky:
            if bez_diakritiky(r).strip() == "meal":
                continue
            bloky[-1][1] += " " + r.strip()
    dny = {}
    for kat, text in bloky:
        casti = re.split(r"(?<=\s)(\d{2,3})(?=\s|$)", " " + text + " ")
        # casti = [text, cena, text, cena, ...]
        jidla = [(casti[i].strip(), int(casti[i + 1])) for i in range(0, len(casti) - 1, 2)]
        for i, (nazev, cena) in enumerate(jidla[:5]):
            vaha = None
            mv = re.match(r"(\d{2,4}\s*g)\s+", nazev)
            if mv:
                vaha, nazev = mv.group(1).replace(" ", ""), nazev[mv.end():]
            nazev = re.sub(r"\s+", " ", nazev).strip(" ,")
            if len(nazev) < 4:
                continue
            den = (pondeli + dt.timedelta(days=i)).isoformat()
            dny.setdefault(den, []).append({"nazev": nazev, "cena": cena, "vaha": vaha, "kategorie": kat})
    for den in dny:   # polévky nahoru jako na webu
        dny[den].sort(key=lambda j: j["kategorie"] != "Polévka")
    return dny

# ---------------------------------------------------------------- vlastnosti a odhad maker
def obsahuje(t, slova):
    return any(s in t for s in slova)

def vlastnosti(j):
    t = bez_diakritiky(j["nazev"])
    f = {}
    f["polevka"] = j["kategorie"] == "Polévka"
    f["smazene"] = (obsahuje(t, ["smaz", "obalov", "hranol", "kroket", "tonkatsu", "nugget", "v testicku",
                                 "fritovan", "trojobal", "langos", "cordon", "strips"])
                    or ("rizek" in t and "prirodni" not in t))
    maso = obsahuje(t, ["vepr", "hovez", "kure", "kuri", "krut", "kach", "kanc", "zverin", "steak", "rosten",
                        "panenk", "krkovic", "gulas", "svickov", "roast", "stehn", "prsa", "prsou", "plec",
                        "zebr", "telec", "jehne", "slanin", "sunk", "sekan", "karbanat", "mlet", "uzenin",
                        "klobas", "burger", "cevap", "bucek", "kotlet", "libov", "vypeck", "biftek", "tatarak",
                        "gyros", "kebab", "chicken", "beef", "pork", "jatr", "srnci", "jelen", "masov",
                        "drubez", "teriyaki s kur", "bacon", "salam", "parek", "rizek", "danci", "hrbet", "bazant",
                        "kralik", "husa", "husi", "kozli", "ragu", "bolognes", "chili con", "kuratk", "jaternic",
                        "jelit", "tlacenk", "prejt", "kapsalon", "wings", "kridla", "kridel", "pulled"]) \
           or re.search(r"\bmas(o|a|em|ove|ovy|ou)\b", t) is not None
    ryba = obsahuje(t, ["losos", "tresk", "ryb", "tunak", "pstruh", "candat", "kapr", "tilapi", "krevet",
                        "makrel", "sled", "pangas", "morsk", "okoun", "dorad"])
    f["maso"] = bool(maso)
    f["ryba"] = ryba
    f["sladke"] = obsahuje(t, ["palacin", "livan", "vdolek", "buchtick", "dukatov", "karamel", "povidl",
                               "slehan", "krupicov", "ovocne knedl", "strudl", "kolac", "dort", "zmrzlin",
                               "nutell", "sirup", "pancake", "muffin", "koblih", "jahodov", "borůvk", "boruvk",
                               "sladk", "skoric", "cokolad", "panna cotta", "tiramisu", "cheesecake", "brownie"]) and not maso
    f["sladke"] = f["sladke"] or j["kategorie"] == "Dezert"
    f["vege"] = not maso and not ryba
    f["tezka"] = obsahuje(t, ["knedl", "hranol", "kase", "kroket", "testovin", "penne", "spaget", "lasagn",
                              "nudl", "noky", "gnocchi", "halusk", "plack", "tortil", "pizza", "chleb", "bulk"])
    f["smetana"] = obsahuje(t, ["smetan", "koprov", "svickov", "syrov", "gratin", "zapec", "zapek", "majonez",
                                "tatarsk", "carbonar", "hollandaise", "bechamel", "krem", "hermelin", "eidam",
                                "parmez", "cheddar", "mozzarel", "grana", "smazeny syr", "dresink"])
    return {k: bool(v) for k, v in f.items()}

def odhad_maker(j, f):
    """Hrubý odhad podle typu masa, gramáže a přílohy. Jen orientační!"""
    t = bez_diakritiky(j["nazev"])
    vaha = None
    if j.get("vaha"):
        m = re.match(r"(\d+)g", j["vaha"].replace(" ", "").lower())
        if m:
            vaha = int(m.group(1))
    if f["polevka"]:
        b = 5 + (7 if f["maso"] or f["ryba"] else 0) + (5 if obsahuje(t, ["cock", "fazol", "hrach", "cizrn"]) else 0)
        s = 12 + (8 if obsahuje(t, ["bramb", "cock", "fazol", "nudl", "tarhon", "kroup", "knedl"]) else 0)
        tuk = 5 + (8 if f["smetana"] else 0) + (5 if obsahuje(t, ["uzenin", "klobas", "slanin"]) else 0)
    elif f["sladke"]:
        b = 12 + (10 if obsahuje(t, ["tvaroh"]) else 0)
        s = 85
        tuk = 20 + (10 if obsahuje(t, ["slehac", "karamel", "maslo", "maslov"]) else 0)
    else:
        b, tuk = 0, 0
        if f["maso"] or f["ryba"]:
            if vaha and vaha <= 250:
                masa = vaha
            elif vaha:
                masa = vaha * 0.35           # např. 300g salát/těstoviny = celková porce
            else:
                masa = 130
            if obsahuje(t, ["gulas", "lasagn", "testovin", "penne", "nudl", "plnen", "rizot", "salat", "tortil"]) and not (vaha and vaha <= 250):
                masa *= 0.8
            if obsahuje(t, ["mlet", "karbanat", "sekan", "klobas", "uzenin", "parek"]):
                b += masa * 0.16
            else:
                b += masa * (0.19 if f["ryba"] else 0.21)
            if obsahuje(t, ["krkovic", "bucek", "zebr", "kach", "klobas", "slanin", "kanc", "vypeck", "uzen", "sekan", "karbanat", "mlet"]):
                tuk += masa * 0.18
            elif obsahuje(t, ["losos", "makrel"]):
                tuk += masa * 0.13
            elif obsahuje(t, ["vepr", "gulas"]):
                tuk += masa * 0.11
            elif obsahuje(t, ["hovez", "rosten", "roast", "svickov", "steak", "biftek"]):
                tuk += masa * 0.08
            else:
                tuk += masa * 0.05
        if obsahuje(t, ["vejc", "vejce"]): b += 7; tuk += 6
        if obsahuje(t, ["cock", "cizrn", "dhal", "hrach"]) or ("fazol" in t and "fazolk" not in t): b += 15
        if obsahuje(t, ["tofu", "tempeh", "tvaroh", "cottage"]): b += 14; tuk += 6
        if obsahuje(t, ["hermelin", "eidam", "syr", "parmez", "grana", "cheddar", "mozzarel", "halloum"]):
            b += 12 if f["vege"] else 5; tuk += 18 if f["vege"] else 7
        prilohy = [("knedl", 65), ("testovin", 80), ("penne", 80), ("spaget", 80), ("lasagn", 55), ("nudl", 70),
                   ("noky", 70), ("gnocchi", 70), ("halusk", 70), ("ryz", 65), ("rizot", 65), ("hranol", 45),
                   ("kroket", 40), ("kase", 35), ("bramb", 40), ("chleb", 35), ("tortil", 40), ("houska", 35),
                   ("kroup", 45), ("bulgur", 45), ("kuskus", 50), ("plack", 50), ("pizza", 90)]
        nalez = sorted({v for k, v in prilohy if k in t}, reverse=True)
        s = (nalez[0] + 0.3 * sum(nalez[1:])) if nalez else 20
        if f["vege"] and not nalez and obsahuje(t, ["salat"]):
            s = 15
        s += 8                                           # omáčky, zelenina
        b += 6                                           # bílkoviny z přílohy
        tuk += 8
        if f["smazene"]: tuk += 22; s += 15
        if f["smetana"]: tuk += 12
    kcal = 4 * b + 4 * s + 9 * tuk
    return {"b": round(b), "s": round(s), "t": round(tuk), "kcal": int(round(kcal, -1))}

# ---------------------------------------------------------------- hlavní běh
def zpracuj(r, dnes, debug):
    konec = r.get("konec", ())
    html = stahni_js(r["url"]) if r.get("js") else stahni(r["url"])
    radky = html_na_radky(html)
    if r.get("parser") == "sodexo_tyden":
        dny = rozparsuj_sodexo_tyden(radky, dnes)
    else:
        dny = rozparsuj_radky(radky, dnes, konec)
    if not dny and not r.get("js"):                 # prázdné? zkusit jako prohlížeč
        try:
            html = stahni_js(r["url"])
            radky = html_na_radky(html)
            dny = rozparsuj_radky(radky, dnes, konec)
        except Exception as e:
            debug.append(f"(prohlížeč selhal: {e})")
    debug.append(f"===== {r['nazev']} ({r['url']})\n" + "\n".join(radky[:400]))
    if r.get("zalozni_url"):
        try:
            html2 = stahni(r["zalozni_url"])
            radky2 = html_na_radky(html2)
            debug.append(f"===== {r['nazev']} – další zdroj ({r['zalozni_url']})\n" + "\n".join(radky2[:400]))
            for k, v in rozparsuj_radky(radky2, dnes, konec).items():
                if k != "bez_data":
                    dny.setdefault(k, v)
        except Exception as e:
            debug.append(f"({r['nazev']} – další zdroj selhal: {e})")
    if "bez_data" in dny:                      # menu bez data bereme jako dnešní
        dny.setdefault(dnes.isoformat(), []).extend(dny.pop("bez_data"))
    for jidla in dny.values():
        for j in jidla:
            j["f"] = vlastnosti(j)
            j["makra"] = odhad_maker(j, j["f"])
    return dny

def uloz_zasobnik(vysledek):
    """Pro stránku hodnocení: skutečná jídla (i z minulých týdnů) + katalog typických obědů."""
    hist_soubor = DATA / "historie_jidel.json"
    try:
        hist = json.loads(hist_soubor.read_text(encoding="utf-8"))
    except Exception:
        hist = []
    znama = {bez_diakritiky(h["nazev"]) for h in hist}
    for r in vysledek["restaurace"]:
        for jidla in r["dny"].values():
            for j in jidla:
                if j["kategorie"] == "Polévka":
                    continue
                k = bez_diakritiky(j["nazev"])
                if k not in znama:
                    znama.add(k)
                    hist.append({"nazev": j["nazev"], "kategorie": j["kategorie"], "vaha": j.get("vaha"),
                                 "zdroj": r["nazev"]})
    hist = hist[-600:]
    hist_soubor.write_text(json.dumps(hist, ensure_ascii=False, indent=0), encoding="utf-8")
    zasobnik = []
    for h in hist:
        zasobnik.append(dict(h))
    katalog = Path(__file__).with_name("katalog.txt")
    if katalog.exists():
        for radek in katalog.read_text(encoding="utf-8").splitlines():
            radek = radek.strip()
            if radek and not radek.startswith("#") and bez_diakritiky(radek) not in znama:
                znama.add(bez_diakritiky(radek))
                zasobnik.append({"nazev": radek, "kategorie": "Hlavní jídlo", "vaha": None, "zdroj": None})
    for j in zasobnik:
        j["f"] = vlastnosti(j)
        if j["kategorie"] == "Dezert" or j["f"]["sladke"]:
            j["kategorie"] = "Dezert"
    (DATA / "jidla.json").write_text(json.dumps(zasobnik, ensure_ascii=False), encoding="utf-8")

def main():
    try:
        from zoneinfo import ZoneInfo
        ted = dt.datetime.now(ZoneInfo("Europe/Prague"))
    except Exception:
        ted = dt.datetime.now()
    dnes = ted.date()
    DATA.mkdir(exist_ok=True)
    vysledek = {"nacteno": ted.strftime("%Y-%m-%dT%H:%M"), "dnes": dnes.isoformat(),
                "restaurace": []}
    debug = []
    zaloha_soubor = DATA / "posledni_uspesne.json"
    try:
        predchozi = json.loads(zaloha_soubor.read_text(encoding="utf-8"))
    except Exception:
        predchozi = {}
    for r in RESTAURACE:
        info = {"id": r["id"], "nazev": r["nazev"], "url": r["url"], "dny": {}, "chyba": None}
        try:
            info["dny"] = zpracuj(r, dnes, debug)
            if not info["dny"]:
                info["chyba"] = "Menu se nepodařilo najít (možná se změnil web restaurace)."
        except Exception as e:
            info["chyba"] = f"Načtení selhalo: {str(e)[:200]}"
        stare = predchozi.get(r["id"])
        if info["chyba"] and stare:
            platne = {d: j for d, j in stare.get("dny", {}).items() if d >= dnes.isoformat()}
            if platne:
                debug.append(f"({r['nazev']}: použito menu z {stare['stazeno']}, chyba: {info['chyba']})")
                info["dny"] = platne
                info["zaloha"] = stare["stazeno"]
                info["chyba"] = None
        elif info["dny"]:
            predchozi[r["id"]] = {"stazeno": vysledek["nacteno"], "dny": info["dny"]}
        vysledek["restaurace"].append(info)
        n = sum(len(v) for v in info["dny"].values())
        print(f"{r['nazev']}: {info['chyba'] or str(n) + ' jídel'}")
    (DATA / "menu.json").write_text(json.dumps(vysledek, ensure_ascii=False, indent=1), encoding="utf-8")
    zaloha_soubor.write_text(json.dumps(predchozi, ensure_ascii=False), encoding="utf-8")
    uloz_zasobnik(vysledek)
    (DATA / "debug.txt").write_text("\n\n".join(debug), encoding="utf-8")

if __name__ == "__main__":
    main()
