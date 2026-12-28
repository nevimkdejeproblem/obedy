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

# Kořeny slov se porovnávají se ZAČÁTKEM slova (kuř → kuřecí, kuře; ne kukuřice).
# Víceslovné výrazy (s mezerou) se hledají jako souvislý text.
def zacina(t, koreny):
    slova = re.findall(r"[a-z0-9]+", t)
    for k in koreny:
        if " " in k:
            if k in t:
                return True
        elif any(s.startswith(k) for s in slova):
            return True
    return False

MASO_JISTE = ["vepr", "hovez", "kure", "kuri", "kurat", "krut", "kach", "kanc", "zverin", "rosten", "panenk", "krkovic",
              "stehn", "prsa", "prso", "prsou", "plec", "zebr", "telec", "jehne", "jehnec", "slanin", "sunk", "uzenin", "uzene maso",
              "klobas", "bucek", "kotlet", "libov", "vypeck", "biftek", "tatarak", "jatr", "srnc", "jelen", "drubez",
              "bacon", "salam", "parek", "park", "danci", "hrbet", "bazant", "kralik", "husa", "husi", "kozli",
              "jaternic", "jelit", "tlacenk", "prejt", "wings", "kridl", "kridel", "ptacek", "ptacky", "kare", "kyta",
              "saltimbocc", "pork", "beef", "chicken", "belly", "roastbeef", "mlet", "mas", "chorizo", "pancett",
              "prosciut", "pastram", "salsic", "kuratk", "drstk", "jazyk", "tlacen", "mortadel", "salami", "steakhouse",
              "burt", "vrabec", "vrabc", "guancial", "amatrician", "cheeseburger", "hamburger", "pstrosi vejce",
              "hot dog", "hotdog", "cigar", "spekacek", "spekack", "ribs", "zebirk", "kuraci", "carne"]
# typy jídel, které bývají s masem, ale existují i bez něj (celerový řízek, fazolový guláš, květákový steak…)
MASO_TYP = ["gulas", "svickov", "steak", "rizek", "rizec", "sekan", "karbanat", "burger", "cevap", "gyros", "kebab",
            "ragu", "bolognes", "chili con carne", "spiz", "spejl", "stroganof", "medailon", "pulled", "konfit",
            "kapsalon", "roast", "teriyaki s kur", "kofta", "masov", "nudlick", "roladk", "rolad", "flank",
            "bolonsk", "cevab", "zavitek", "zavitk", "carbonar", "sekana", "sekanou", "plnen paprik", "musak", "moussak",
            "lasagne bolog", "tacos", "fajitas", "kotlet"]
# slovo PŘÍMO u typu jídla, které z něj dělá bezmasou variantu (celerový řízek, ragú z fazolí)
VEGE_SLOZKA = ["cockov", "cizrn", "fazol", "sojov", "soj", "tofu", "seitan", "tempeh", "houbov", "hlivov", "zampion",
               "zeleninov", "celerov", "kvetakov", "cuketov", "lilkov", "dynov", "brokolic", "falafel", "jackfruit",
               "quorn", "syrov", "mrkvov", "repov", "spenatov", "cock", "hub", "zeleniny", "lusteni", "veget", "vegan",
               "batat", "kesu", "orech", "tofu"]
RYBA = ["losos", "tresk", "ryb", "tunak", "tuna", "pstruh", "candat", "kapr", "tilapi", "krevet", "makrel", "sled",
        "pangas", "morsk", "okoun", "dorad", "chobot", "kalamar", "musl", "sardin", "ancovi", "mahi", "halibut",
        "sumec", "stik", "platyz", "kambal", "surimi", "sepi"]

def vlastnosti(j):
    t = bez_diakritiky(j["nazev"])
    slova = re.findall(r"[a-z0-9]+", t)
    f = {}
    f["polevka"] = j["kategorie"] == "Polévka"
    f["smazene"] = (zacina(t, ["smaz", "obalov", "hranol", "kroket", "tonkatsu", "nugget", "v testicku", "fritovan",
                               "trojobal", "langos", "cordon", "strips", "cornflak", "schnitz", "tempur", "panko",
                               "nuget", "karaag", "kaarag", "katsu", "fish and chips", "tempura"])
                    or (zacina(t, ["rizek", "rizec", "rizk"]) and not zacina(t, ["prirodn"])))
    vege_znacka = any(w in ("vege", "veggie", "vegan", "vegani") or w.startswith(("vegetarian", "vegansk", "bezmas"))
                      for w in slova)
    # "mas" musí být samostatné slovo maso/masa/masem/masový…, ne "máslo"
    jiste = [k for k in MASO_JISTE if k != "mas" and zacina(t, [k])]
    if any(re.fullmatch(r"mas(o|a|e|em|ove|ovy|ova|ovou|ovym|ovych|ou)", s) for s in slova):
        jiste.append("maso")
    jiste = [k for k in jiste if not (k == "krut" and zacina(t, ["kruton"]))]
    # typ jídla (řízek, guláš, ragú…) = maso, pokud u něj přímo nestojí bezmasá surovina
    typ = False
    vic = [k for k in MASO_TYP if " " in k and k in t]
    if vic:
        typ = True
    for i, w in enumerate(slova):
        if any(w.startswith(k) for k in MASO_TYP if " " not in k):
            okoli = slova[max(0, i - 1):i] + [x for x in slova[i + 1:i + 4] if x not in ("z", "ze", "s", "se", "a", "na", "bilych", "cervene", "cervenych")][:1]
            if not any(o.startswith(tuple(VEGE_SLOZKA)) for o in okoli):
                typ = True
    maso = bool(jiste) or typ
    ryba = zacina(t, RYBA)
    if vege_znacka:                      # "vege/veggie/vegan/vegetariánské/bezmasé" = nikdy maso ani ryba
        maso = ryba = False
    if ryba and not jiste:               # tuňákový steak, rybí karbanátek = ryba, ne maso
        maso = False
    f["maso"] = bool(maso)
    f["ryba"] = bool(ryba)
    f["sladke"] = zacina(t, ["palacin", "livan", "vdolk", "vdolek", "buchtick", "dukatov", "karamel", "povidl",
                             "slehac", "slehack", "krupicov", "ovocne knedl", "strudl", "kolac", "dort", "zmrzlin",
                             "nutell", "sirup", "pancake", "muffin", "koblih", "jahodov", "boruvkov", "sladk", "skoric",
                             "cokolad", "panna cotta", "tiramisu", "cheesecake", "brownie", "pudink", "lavakak"]) \
                  and not maso and j["kategorie"] != "Polévka"
    f["sladke"] = f["sladke"] or j["kategorie"] == "Dezert"
    f["vege"] = not maso and not ryba
    f["tezka"] = zacina(t, ["knedl", "hranol", "kase", "kroket", "testovin", "penne", "spaget", "lasagn", "nudl",
                            "noky", "gnocchi", "halusk", "plack", "tortil", "pizza", "chleb", "bulk", "bulc"])
    f["smetana"] = zacina(t, ["smetan", "koprov", "svickov", "syrov", "gratin", "zapec", "zapek", "majonez", "tatarsk",
                              "carbonar", "hollandaise", "bechamel", "krem", "hermelin", "eidam", "parmez", "cheddar",
                              "mozzarel", "grana", "dresink", "gorgonzol"])
    return {k: bool(v) for k, v in f.items()}

def odhad_maker(j, f):
    """Odhad maker pro polední restaurační porci: maso + tuk na vaření + příloha + omáčka + sýr/vejce/luštěniny + zelenina.
    Hodnoty jsou pro běžné restaurační porce (např. 250 g vařené rýže, 5–6 knedlíků, 180 g hranolek)."""
    t = bez_diakritiky(j["nazev"])
    has = lambda *k: any(x in t for x in k)
    vaha = None
    if j.get("vaha"):
        mv = re.match(r"(\d+)g", j["vaha"].replace(" ", "").lower())
        if mv:
            vaha = int(mv.group(1))
    P = C = F = 0.0
    if f["polevka"]:
        P, C, F = 5, 8, 4
        if has("krem", "smetan", "kulajd"): F += 10; C += 6
        if f["maso"] or f["ryba"]: P += 8; F += 3
        if has("cock", "fazol", "hrach", "cizrn"): P += 6; C += 12
        if has("bramb", "nudl", "tarhon", "kroup", "knedl", "rize", "ryz"): C += 12
        if has("gulas", "drstk", "uzen", "klobas", "slanin"): F += 8
    elif f["sladke"] or j["kategorie"] == "Dezert":
        P, C, F = 6, 55, 18
        if has("slehac", "smetan", "mascarpon", "panna cotta", "tvaroh", "cheesecake", "maslo", "karamel"): F += 8
        if has("palacin", "livan", "knedlik", "buchtick", "vdol", "kolac"): C += 20; P += 6
    elif has("lasagn"):
        P, C, F = (20, 55, 25) if f["vege"] else (36, 55, 38)
    elif has("pizza"):
        P, C, F = 32, 100, 34
    else:
        # --- maso / ryba
        if f["maso"] or f["ryba"]:
            if vaha and vaha <= 260:
                masa = vaha
            elif vaha:
                masa = vaha * 0.35
            elif has("testovin", "penne", "spaget", "nudl", "tagliat", "halusk", "noky", "gnocchi", "rizot", "salat", "wrap", "tortil", "burrito", "quesad", "sandwich", "bowl", "kari", "curry", "chilli", "ragu", "biriyani", "biryani"):
                masa = 110
            else:
                masa = 130
            if has("mlet", "karbanat", "sekan", "klobas", "uzenin", "parek", "burger", "cevap", "kofta"):
                pf, ff = 0.16, 0.18
            elif has("krkovic", "bucek", "pork belly", "zebr", "kach", "vypeck", "konfit"):
                pf, ff = 0.18, 0.22
            elif has("losos", "makrel"):
                pf, ff = 0.20, 0.13
            elif f["ryba"]:
                pf, ff = 0.19, 0.03
            elif has("kure", "kuri", "krut", "chicken", "drubez"):
                pf, ff = 0.23, (0.09 if has("stehn", "trhan", "kridl", "wings") else 0.03)
            elif has("hovez", "rosten", "roast", "svickov", "steak", "biftek", "flank", "ptacek", "znojem", "segedin", "gulas"):
                pf, ff = 0.21, 0.09
            elif has("danci", "kanc", "jelen", "srnc", "zverin"):
                pf, ff = 0.22, 0.05
            else:                                   # vepřové a ostatní
                pf, ff = 0.20, 0.10
            P += masa * pf; F += masa * ff
        # --- obalování a smažení (hranolky se počítají jako příloha, ne tady)
        t_bez = t
        for k in ("smazene bramborove hranol", "smazenymi hranol", "smazene hranol", "smazene bram", "smazena cibul",
                  "smazenou cibul", "smazene cibul", "smazena kari ryze", "smazena ryze"):
            t_bez = t_bez.replace(k, " ")
        obalovane = any(k in t_bez for k in ("smaz", "obalov", "trojobal", "rizek", "rizeck", "strips", "cornflak",
                                               "nugget", "tonkatsu", "cordon", "v testicku", "fritovan", "langos"))
        if obalovane:
            F += 28; C += 22; P += 6
        else:
            F += 10                                 # tuk na vaření / máslo do omáčky
        if has("smazena cibul", "smazenou cibul", "smazene cibul"):
            F += 8; C += 6
        C += 8                                      # zelenina, zahuštění
        # --- příloha (hlavní naplno, další na 60 %)
        PRILOHY = [
            (("bramborov knedl", "bramborove knedl", "bramborovymi knedl"), (75, 2, 5)),
            (("knedl",), (85, 3, 12)),
            (("halusk",), (80, 4, 8)),
            (("noky", "gnocchi"), (75, 4, 6)),
            (("testovin", "penne", "spaget", "nudl", "tagliat", "pasta", "makaron", "soba"), (80, 3, 13)),
            (("rizot",), (75, 12, 8)),
            (("ryz", "biriyani", "biryani", "pilaf"), (75, 3, 6)),
            (("kuskus", "bulgur", "pohank", "quinoa", "kroup"), (60, 3, 9)),
            (("hranol", "chips", "chipsy", "batatove hranol"), (60, 25, 6)),
            (("americke bramb",), (50, 16, 5)),
            (("gratin",), (35, 25, 8)),
            (("bramborovy salat", "bramborovym salat", "bramborovy salat"), (40, 22, 4)),
            (("kroket",), (45, 22, 5)),
            (("kase", "pyre", "stouchan"), (40, 14, 5)),
            (("pecene bramb", "pecenymi bramb", "pecenym bramb", "grenaill", "opecene bramb", "opeceny bramb", "rozmarynov"), (45, 12, 4)),
            (("bramb",), (45, 1, 4)),
            (("tortil", "wrap", "burrito", "quesad", "chimichang", "enchilad", "taco", "fajit"), (50, 10, 9)),
            (("burger", "sandwich", "bageta", "bulk", "houska", "chleb", "topink", "pita", "toast"), (45, 6, 8)),
        ]
        nalez = []
        zbyle = t
        for klice, hodn in PRILOHY:
            if any(k in zbyle for k in klice):
                nalez.append(hodn)
                for k in klice:
                    zbyle = zbyle.replace(k, " ")
        nalez.sort(key=lambda h: -(4 * h[0] + 9 * h[1] + 4 * h[2]))
        PORCE = 0.85                                # polední porce bývají menší než "plný talíř"
        for i, (c, fat, p) in enumerate(nalez):
            k = PORCE * (1.0 if i == 0 else 0.6)
            C += c * k; F += fat * k; P += p * k
        if not nalez:
            C += 10
        if has("s maslem", "maslov", "na masle") and nalez:
            F += 8
        # --- omáčky a dresinky
        if has("smetan", "krem", "svickov", "koprov", "stroganof", "syrov", "gorgonzol", "carbonar", "bechamel", "na pepri", "hribkov", "houbov", "na houbach") and not has("gratin", "zakysan"):
            F += 22; C += 10; P += 3
        elif has("demi", "stav", "omack", "ragu", "sipkov", "svestkov", "brusink", "na cesneku", "na paprice", "po cikansku"):
            F += 8; C += 10
        if has("rajsk", "rajcat", "bolognes", "boloňs", "arrabbiat", "pomodor"):
            F += 6; C += 10
        if has("kokos", "curry", "kari", "masala", "korma"):
            F += 18; C += 8
        if has("bbq", "teriyaki", "sladkokysel", "gochujang", "kung pao", "medov", "sweet chilli", "chutney"):
            C += 15; F += 6
        if has("majonez", "tatarsk", "aioli", "dresink", "ranch", "remoulad", "caesar"):
            F += 20; C += 2
        if has("tzatzik", "tzaziki", "raita", "zakysan", "jogurt"):
            F += 5; C += 4; P += 3
        # --- další bílkoviny
        if has("hermelin", "eidam", "gouda", "camembert", "mozzarel", "cheddar", "parmez", "grana", "feta", "halloum", "syr", "gran-moravia", "gran moravia"):
            hlavni_syr = f["smazene"] or re.match(r"\s*(smazen\w* |obalovan\w* |grilovan\w* |peceny |pecena )?(syr|hermelin|eidam|gouda|camembert|halloum|feta|niva|cottage)", t)
            if f["vege"] and hlavni_syr and not has("syrov"):
                P += 18; F += 20
            elif f["vege"] and not has("syrov"):
                P += 9; F += 10
            else:
                P += 7; F += 10
        if has("vejce", "vejci", "vajic", "vajick"):
            P += 7; F += 7
            if has("sazen"): F += 4
        if has("cock", "cizrn", "dhal", "hrach") or ("fazol" in t and "fazolk" not in t):
            if re.match(r"\s*(\w+ ){0,2}(cock|cizrn|fazol|dhal|hrach)", t):      # luštěniny jsou základ jídla
                P += 15; C += 35; F += 3
            else:                                                            # jen jedna ze složek
                P += 10; C += 24; F += 2
        if has("edamame"):
            P += 8; C += 6; F += 4
        if has("tofu", "tempeh", "seitan"):
            P += 15; F += 9; C += 4
        if has("slanin", "sunk", "prosciut", "saltimbocc", "pancett") and not (f["maso"] and has("sunkofle")):
            P += 6; F += 8
        if has("sunkofle"):
            C += 60; F += 10
        if has("orech", "arasid", "kesu", "slunecnic", "semin", "piniov"):
            F += 10; P += 4
        if has("avokad", "guacamol"):
            F += 12
        if has("olivy", "olivami", "olivov"):
            F += 5
    kcal = 4 * P + 4 * C + 9 * F
    return {"b": round(P), "s": round(C), "t": round(F), "kcal": int(round(kcal, -1))}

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
    DEZERTY = ("panna cotta", "dort", "tiramisu", "cheesecake", "brownie", "zmrzlin", "muffin", "kolac", "strudl",
               "strudel", "pudink", "mousse", "creme brulee", "makronk", "sorbet", "parfait", "dezert", "zakusek",
               "rezy", "buchta", "crumble", "fondant", "cupcake", "eclair", "vetrnik", "laskonk", "medovnik")
    for jidla in dny.values():
        for j in jidla:
            if j["kategorie"] != "Polévka" and any(k in bez_diakritiky(j["nazev"]) for k in DEZERTY):
                j["kategorie"] = "Dezert"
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
