"""Záludné názvy jídel a správná odpověď. Spuštění: python scraper/test_kategorie.py"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from scrape import vlastnosti

# (název, maso, ryba, smažené, sladké)
PRIPADY = [
    ("Mexická Veggie Chimichanga, mozzarella, fazole, kukuřice, paprika, avokádo", False, False, False, False),
    ("Kuřecí stehno s kukuřicí a bramborem", True, False, False, False),
    ("Krémová dýňová polévka s krutonky", False, False, False, False),
    ("Krůtí prsa na grilu, rýže", True, False, False, False),
    ("Omeleta se sýrem a pažitkou", False, False, False, False),
    ("Fazolový guláš s chlebem", False, False, False, False),
    ("Hovězí guláš, houskový knedlík", True, False, False, False),
    ("Celerový řízek, bramborová kaše", False, False, True, False),
    ("Vepřový řízek, bramborový salát", True, False, True, False),
    ("Květákový steak s bylinkovým máslem", False, False, False, False),
    ("Tuňákový steak, zeleninový kuskus", False, True, False, False),
    ("Houbové ragú s noky", False, False, False, False),
    ("Dančí ragú, karlovarský knedlík", True, False, False, False),
    ("Čočková bolognese s penne", False, False, False, False),
    ("Spaghetti bolognese", True, False, False, False),
    ("Zeleninové karbanátky, bramborová kaše", False, False, False, False),
    ("Karbanátky se šťouchanými bramborami", True, False, False, False),
    ("Vlažný salát s máslovou dýní", False, False, False, False),
    ("Vepřová panenka na másle", True, False, False, False),
    ("Kapary, rajčata a těstoviny", False, False, False, False),
    ("Pečený pstruh na másle", False, True, False, False),
    ("Smažený sýr, hranolky, tatarská omáčka", False, False, True, False),
    ("Vegetariánské kari s cizrnou", False, False, False, False),
    ("Veggie burger s batátovými hranolky", False, False, True, False),
    ("Hovězí burger s cheddarem", True, False, False, False),
    ("Palačinky s jahodovou marmeládou", False, False, False, True),
    ("Masové špejle s tzatziki", True, False, False, False),
    ("Bramborové knedlíky s máslem a strouhankou", False, False, False, False),
    ("Kuřecí řízečky v cornflakes", True, False, True, False),
    ("Přírodní vepřový řízek, rýže", True, False, False, False),
    ("Zapečené brambory se smetanou", False, False, False, False),
    ("Rybí prsty, bramborová kaše", False, True, False, False),
    ("Krevety na česneku s bagetou", False, True, False, False),
    ("Kuřecí kari s rýží", True, False, False, False),
    # skutečné názvy z menu, které se dřív spletly
    ("Spicy pork belly on a lentil salad with sautéed vegetables", True, False, False, False),
    ("Holandský řízek, bramborová kaše, kyselá okurka", True, False, True, False),
    ("Sekaný máslový řízek s bramborovou kaší a okurkovým salátkem", True, False, True, False),
    ("Boloňské špagety s bazalkou a parmezánem", True, False, False, False),
    ("Bramborové noky s boloňskou směsí, sýrem gran-moravia a rukolou", True, False, False, False),
    ("Buřty na našem černém pivu, zelenina a podmáslový chléb", True, False, False, False),
    ("Cheeseburger s cheddarem, čerstvou zeleninou, hranolkami a česnekovou majonézou", True, False, True, False),
    ("Chilli con carne se zakysanou smetanou, jalapenos, basmati rýže", True, False, False, False),
    ("Moravský vrabec, dušené zelí a bramborové knedlíky", True, False, False, False),
    ("Záhorácký závitek se šťouchanými bramborami s libečkem a cibulí", True, False, False, False),
    ("Čevabčiči, vařený brambor, hořčice, cibule, okurky", True, False, False, False),
    ("Pštrosí vejce s máslovou bramborovou kaší a okurkovým salátkem", True, False, False, False),
    ("Strozzapreti Amatriciana s rajčatovou omáčkou, guanciale a sýrem Pecorino Romano", True, False, False, False),
    ("Hot-dog s nakládanou zeleninou a pivovarským cigárem od našich řezníků", True, False, False, False),
    ("Wrap plněný ragů z bílých fazolí s kimchi a čerstvým koriandrem, hranolky a majonéza", False, False, True, False),
    ("Steak z lososa s pečeným fenyklem a omáčkou z kerblíku", False, True, False, False),
    ("Veggie Musaka, brambory, lilek, rajčata, červená čočka, mozzarella", False, False, False, False),
    ("Smažený karbanátek s máslovou bramborovou kaší a salátkem coleslaw", True, False, True, False),
    ("Obalovaný květák, petrželový brambor, tatarská omáčka", False, False, True, False),
    ("Indický dhál z červené čočky a rýže basmati", False, False, False, False),
    ("Wrap s vepřovými nugetami, ledovým salátem a majonézou", True, False, True, False),
    ("Kuřecí Kaarage, japonský zelný salát, jasmínová rýže", True, False, True, False),
    ("Koprová omáčka s vajíčkem a houskovým knedlíkem", False, False, False, False),
]

chyby = 0
for nazev, maso, ryba, smaz, sladke in PRIPADY:
    f = vlastnosti({"nazev": nazev, "kategorie": "Hlavní jídlo"})
    ok = (f["maso"], f["ryba"], f["smazene"], f["sladke"]) == (maso, ryba, smaz, sladke)
    if not ok:
        chyby += 1
        print(f"CHYBA: {nazev}\n   čekám maso={maso} ryba={ryba} smažené={smaz} sladké={sladke}\n"
              f"   je    maso={f['maso']} ryba={f['ryba']} smažené={f['smazene']} sladké={f['sladke']}")
print(f"{len(PRIPADY) - chyby}/{len(PRIPADY)} v pořádku")
sys.exit(1 if chyby else 0)
