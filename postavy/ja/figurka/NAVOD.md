# Šimon – figurka, klíčenka a model v životní velikosti

Tvůj sken z `postavy/ja` převedený na postavu, se kterou jde hýbat, hotové modely pro 3D tisk a chill guy 1:1.

![Přehled póz a tiskových modelů](nahledy/prehled.png)

## Kde začít

- **Chceš něco rovnou vytisknout:** vezmi si soubor ze složky `tisk` a otevři ho ve sliceru ([tabulka](#hotové-soubory-pro-tisk)).
- **Chceš si postavu napózovat sám:** otevři `simon_figurka.blend` ([návod](#jak-s-postavou-hýbat-v-blenderu)).
- **Chceš model v životní velikosti:** otevři `chill_guy_zivotni_velikost.blend` ([návod](#chill-guy-v-životní-velikosti)).

### První otevření v Blenderu

Platí pro oba soubory `.blend`. Potřebuješ Blender 5.3, na tomhle Macu už je.

1. Blender ohlásí „For security reasons, automatic execution of Python scripts in this file was disabled“.
   Zvol **Allow Execution**, ne modré Continue Safely. Skript jen přidává panel s tlačítky.
2. Když se objeví i uvítací okno Quick Setup, klikni v něm dole na **Continue**.
3. Panel s tlačítky je vpravo ve 3D okně v záložce **Simon** nebo **Chill guy**. Když postranní panel nevidíš,
   zmáčkni **N**.

Když jsi omylem zvolil Continue Safely, otevři soubor znovu. Panel jde zapnout i ručně: nahoře záložka **Scripting**,
v hlavičce textového editoru rozbal seznam textů (ikona vlevo od „New“), vyber `simon_nastroje.py` nebo
`chill_guy_dily.py` a klikni na ▶ (Run Script).

## Co je ve složce

| Soubor | K čemu je |
|---|---|
| `simon_figurka.blend` | Postava s kostrou, sedm hotových póz, posuvník úsměvu a tlačítko na export pro tisk |
| `chill_guy_zivotni_velikost.blend` | Samostatný soubor: chill guy v životní velikosti a panel, který ho rozdělí na díly pro tiskárnu |
| `tisk/*.stl` | Modely pro tiskárnu (v milimetrech, vodotěsné) |
| `tisk/zprava.json`, `tisk/overeni/*.json` | Kontroly každého STL (rozměry, objem, tloušťky, vodotěsnost) |
| `nahledy/*.png` | Obrázky póz, tiskových modelů a map tloušťky stěn |
| `simon_rig.glb` | Postava s kostrou v A-póze pro jiné programy (Godot, web; Unity potřebuje balíček glTFast). Pózy v něm nejsou, úsměv je morph target |
| `pozy/` | Uložené pózy (natočení kostí, u Chill guy i úsměv) |
| `skripty/` | Skripty, kterými to vzniklo |

## Hotové soubory pro tisk

| Soubor | Póza | Rozměr (mm) | Objem |
|---|---|---|---|
| `klicenka_palce_nahoru_60mm.stl` | Palce nahoru | 22,8 × 14,6 × 69,0 | 5,3 cm³ |
| `klicenka_objeti_60mm.stl` | Objetí (sám sebe) | 18,4 × 15,9 × 68,5 | 5,3 cm³ |
| `klicenka_ruce_na_pasku_60mm.stl` | Ruce na pásku | 18,2 × 15,2 × 68,9 | 5,1 cm³ |
| `klicenka_chill_guy_60mm.stl` | Chill guy | 21,2 × 13,0 × 69,1 | 5,2 cm³ |
| `figurka_palce_nahoru_150mm.stl` | Palce nahoru | 56,1 × 37,5 × 153,0 | 74,2 cm³ |
| `figurka_objeti_150mm.stl` | Objetí (sám sebe) | 49,4 × 40,9 × 151,9 | 73,4 cm³ |
| `figurka_objeti_nekoho_150mm.stl` | Objetí (někoho) | 57,7 × 52,0 × 151,0 | 75,4 cm³ |
| `figurka_otevrena_naruc_150mm.stl` | Otevřená náruč | 106,6 × 51,2 × 152,7 | 75,8 cm³ |
| `figurka_shaka_150mm.stl` | Shaka (hang loose) 🤙🤙, ruce u pasu | 59,7 × 38,7 × 153,1 | 74,2 cm³ |
| `figurka_ruce_na_pasku_150mm.stl` | Ruce na pásku | 49,4 × 39,3 × 152,5 | 71,9 cm³ |
| `figurka_chill_guy_150mm.stl` | Chill guy | 52,6 × 36,1 × 153,1 | 72,1 cm³ |

Výška 60 / 150 mm je postava od podrážky po temeno v klidové póze. Klíčenka má navíc očko (díra 4,5 mm)
a podstavec 2 mm, figurka podstavec 3 mm. Soubory jsou v milimetrech, slicer je načte ve správné velikosti.
Rady k tisku jsou [níž](#jak-tisknout-figurky-a-klíčenky).

## Chill guy v životní velikosti

![Chill guy 1:1 celý a rozdělený na díly](nahledy/chill_guy_zivotni_velikost.png)

`chill_guy_zivotni_velikost.blend` je jedno plné uzavřené těleso s barevnou texturou, vysoké 171,2 cm i s botami
a vlasy, 60 cm široké a 34 cm hluboké. Kostru nemá, je jen na dělení a tisk.

### Rozdělení na díly

Všechno je v panelu **Chill guy** vpravo.

1. **Výška postavy:** 171,2 cm vychází ze skenu. Když to nesedí, přepiš ji a model se zvětší nebo zmenší.
2. **Největší díl:** zadej ho podle tiskárny (tabulka níž) a klikni na **1. Navrhnout řezy**. Oranžové obdélníky, které
   se objeví kolem postavy, jsou řezy. Návrh se vyhýbá obličeji a logu, hlavu odděluje šikmo pod bradou.
3. Řezy si můžeš upravit: posunout (**G**), otočit (**R**), smazat (**X**) nebo přidat (**Shift+D**). Obdélník musí
   zakrývat většinu místa, které má rozříznout. Nové kliknutí na tlačítko 1 tvoje úpravy smaže.
4. **2. Rozdělit na díly** vyrobí uzavřené díly s otvory na kolíky. Původní model zůstane, jen se schová.
5. **Rozložit / složit díly** ukáže, jak díly do sebe patří, i s jejich názvy.
6. **3. Exportovat díly (STL)** uloží do složky `chill_guy_dily` vedle souboru:
   - díly v milimetrech, už otočené rovnou plochou řezu na podložku,
   - `seznam_dilu.csv`: rozměry, odhad filamentu, počet otvorů a kam díl patří,
   - `postup_lepeni.txt`: v jakém pořadí díly slepit.

   Další export ten předchozí nahradí.

Tlačítka 1 a 2 počítají asi 10 až 25 vteřin a Blender mezitím nereaguje. Kroky se vracejí jako obvykle přes Cmd+Z.
Řezy a díly v souboru zůstanou, jen když ho uložíš (Cmd+S).

- **Smazat díly a ukázat model** vrátí celý model i s řezy.
- Když změníš **výšku** nebo **velikost dílu**, klikni znovu na tlačítka 1, 2 a 3. Když změníš jen **otvory**,
  stačí 2 a 3.
- **Uložit celý model (STL)** uloží postavu v jednom kuse, kdybys ji chtěl rozříznout až ve sliceru (nástroj Cut).

| Tiskárna | Do panelu zadej | Dílů | Kolíků | Filament (odhad) |
|---|---|---|---|---|
| Bambu A1 mini (180 × 180 × 180) | 175 × 175 × 175 | 55 | 175 | asi 13,5 kg |
| skoro každá od 210 × 210 × 210 | 208 × 208 × 208 (výchozí) | 37 | 124 | asi 12,6 kg |
| Prusa MK4 (250 × 210 × 220) | 245 × 205 × 215 | 35 | 109 | asi 12,4 kg |
| Ender 3 (220 × 220 × 250) | 215 × 215 × 245 | 32 | 95 | asi 12,3 kg |
| Bambu A1, P1, X1 (256 × 256 × 256) | 250 × 250 × 250 | 28 | 80 | asi 11,7 kg |
| plocha 300 × 300 × 300 a větší | 295 × 295 × 295 | 21 | 55 | asi 11,4 kg |

Filament je odhad pro 3 perimetry a výplň 5 %, bez podpěr. Pro jinou tiskárnu zadej rozměry podložky zmenšené aspoň
o 2 mm: díl může vyjít až o 1,5 mm větší, než zadáš.

Obličej zůstane vcelku u všech velikostí z tabulky kromě A1 mini, kde jeden řez vede přes čelo. Když postavu zvětšíš nad
180 cm, projde řez čelem i u dílů 208 mm. Celá hlava v jednom kuse vyjde až u 295 mm. U A1 mini má jeden malý kousek
moc malý styk na kolík, ten se jen přilepí.

### Tisk a slepení

- **Nejdřív vytiskni jeden malý díl** s otvorem a zkus do něj zasunout kolík. Ve výchozím nastavení je to
  `dil_33_rukav_L_vzadu` (asi 40 g), jinak vyber nejlehčí díl ze `seznam_dilu.csv`. Když kolík nejde zasunout nebo
  se viklá, změň v panelu **Průměr otvoru** a klikni znovu na 2 a 3.
- **Kolíky:** dřevěné 8 × 40 mm (truhlářské). Otvor má 8,4 mm a v každém dílu 21 mm hloubky.
- **Nastavení:** 3 perimetry, výplň 5 %, vrstva 0,2–0,3 mm. Boty a lýtka nesou celou váhu, těm dej 4 až 5 perimetrů
  a výplň 15–20 %.
- **Podpěry** zapni. Ve výchozím nastavení je potřebuje hlavně 14 dílů z 37.
- **Límec (brim)** se k největším dílům nevejde: díl 208 mm zabere podložku 210 mm skoro celou. Když ho chceš, zadej
  menší díl.
- **Filament a čas:** počítej se 13 až 14 cívkami po 1 kg. Rychlé tiskárně to hrubým odhadem zabere 150 až 300 hodin,
  pomalejší 600 až 900. Tryska 0,6 mm to zkrátí.
- **Lepení:** drž se `postup_lepeni.txt`, jinak by některé díly přes kolíky nešly zasunout. Na velké plochy se hodí
  dvousložkový epoxid, na malé díly stačí vteřinové lepidlo v gelu. V názvech je `_L` tvoje levá a `_P` pravá strana.
- **Spáry budou vidět**, nejvíc ta pod hlavou: vede po krku a pod čelistí, v kapuci je schovaná jen vzadu. Zatmel
  je, přebrus a přebarvi.
- **Barvy:** oči, tkaničky, logo a švy jsou jen v textuře, ne v tvaru. Na nebarveném výtisku budou místo očí hladké
  důlky, takže je musíš namalovat.
- **Křehké místo:** levá šňůrka mikiny je u límce asi 4 cm volná a jen 4 až 6 mm silná. Opatrně s podpěrami.

**Pozor na převržení.** Hotová postava váží přes 10 kg a převrátí se už při náklonu asi o 7° dozadu. Stačí do ní ve
výšce hrudníku strčit silou, jako když zvedáš litr mléka. Přišroubuj ji přes boty k široké desce, popruhem ji
zajisti ke zdi a nenechávej ji volně stát u malých dětí nebo zvířat.

## Jak s postavou hýbat v Blenderu

Otevři `simon_figurka.blend`. V panelu **Simon** vpravo:

- Tlačítka nahoře přepínají pózy. **A-póza (výchozí)** vrátí všechno do původního stavu.
- Posuvník **Úsměv** zvedá koutky úst: 0 je výraz ze skenu, 1 zřetelný úsměv. Póza Chill guy si ho sama nastaví
  na 0,8, ostatní pózy a A-póza ho vracejí na 0.

Obrázek zepředu vyrenderuje **F12**. Kamera a světlo jsou v seznamu objektů schované, aby nepřekážely, F12 s nimi počítá.

Stejné pózy jsou i v knihovně póz Blenderu (Asset Browser → Current File). Ta ale nastavuje jen kosti, úsměv
a doporučené hodnoty pro tisk nastavují jen tlačítka v panelu. Pro tisk proto pózu vybírej tlačítkem.

### Vlastní póza

1. Klikni na kostru (kosti jsou vidět skrz tělo).
2. **Ctrl+Tab** přepne do Pose Mode.
3. Klikni na kost a zmáčkni **R** (otáčení). **R R** je volné otáčení, **X / Y / Z** po R omezí osu.
4. **Alt+R** (na Macu Option+R) vrátí otočení vybrané kosti, Alt+S měřítko a Alt+G posun. Úplný návrat dělá
   tlačítko A-póza.
5. Hotovou pózu ulož v panelu: napiš název a klikni na **Uložit** (uloží se i úsměv). Pak ulož soubor (Cmd+S),
   jinak se ztratí.

Postupuj od ramene k prstům. Je jedno, jestli postavu ve scéně posuneš nebo otočíš, export s tím počítá. Posouvej
ale kostru (objekt `Simon_kostra`), ne samotnou síť `Simon`: ta je ke kostře připojená a posunutá zvlášť by se při
pózování deformovala.

Jednu věc tenhle sken nemá rád: **kroucení nadloktí kolem vlastní osy.** Mikina má v podpaží hodně volné látky
a ta se při zkrutu paže v rameni mačká a trhá. Když chceš předloktí namířit jinam, otoč raději kostí předloktí
(ForeArm) v lokti.

### Tisk vlastní pózy

V panelu **Simon** dole:

1. **Typ:** Klíčenka (60 mm, očko) nebo Figurka (150 mm, větší podstavec).
2. Uprav, co potřebuješ: výšku, očko, podstavec, ruce, vyhlazení podpaží. Do pole **Soubor** napiš jméno, jinak další
   export přepíše ten předchozí. Háčky a čárky se z názvu souboru vynechají.
3. **Exportovat STL**. Trvá to 5 až 20 vteřin a Blender mezitím nereaguje. Soubor se uloží do složky `tisk`
   a v panelu se vypíše kontrola sítě.

**Vytvořit tiskový model** udělá totéž bez uložení: vedle postavy se objeví šedý model, jak bude výtisk vypadat.

Ruce mají ve výchozím nastavení skutečnou velikost (Zvětšení rukou 1,0) a prsty jsou zesílené o 0,15 mm na stranu.
Kdyby se palce při tisku lámaly, přidej **Zesílení rukou** (0,25–0,3 mm).

**Vyhlazení podpaží** se hodí u póz s pažemi dole u těla: látka mikiny se tam jinak mačká do hřebínků a štěrbin,
které by na výtisku vypadaly jako jizvy. Hodnota 25 je vyhladí, 0 nechá sken beze změny. U zvednuté paže samo
slábne (od 40° mezi nadloktím a směrem dolů) a nad 60° se vypne.

Tlačítko pózy nastaví i hodnoty, které se k póze vážou:

| Póza | Zesílení rukou | Vyhlazení podpaží |
|---|---|---|
| Ruce na pásku, Chill guy | 0 (ruce leží na těle nebo jsou schované) | 25 |
| Shaka | 0,15 mm | 25 |
| ostatní | 0,15 mm | 0 |

Výšku, očko a podstavec tlačítko pózy nemění, ty vrací jen přepnutí typu. Vlastní póza si při uložení zapamatuje
hodnoty, které jsou zrovna v panelu, a to pro zvolený typ. Pro druhý typ je převezme od pózy, ze které vznikla.

## Jak tisknout figurky a klíčenky

Platí pro běžnou FDM tiskárnu s tryskou 0,4 mm.

- **Klíčenka:** vrstva 0,08–0,12 mm, 4 perimetry, výplň 100 %, stromové (organické) podpěry jen od podložky.
  Materiál raději PETG nebo houževnaté PLA (PLA+/Tough), obyčejné PLA je křehké.
- **Poloha:** nastojato na podstavci je nejjednodušší a obličej vyjde nejlíp. Zakloněná o 30–45° dozadu bývá
  pevnější (vrstvy jdou přes nohy a krk šikmo, spoj má větší plochu), ale chce víc podpěr.
- **Figurka 150 mm:** PLA, nastojato, vrstva 0,12 mm, 3–4 perimetry, výplň 15–20 %, podpěry pod rukama.
  Podpěry u prstů odstraňuj opatrně.
- **Shaka:** ruce přesahují podstavec asi o 3 mm dopředu a o 5 mm do stran a malíčky míří dolů. Zkontroluj, že pod
  nimi slicer podpěry opravdu postavil.
- **Ruce na pásku:** ruce a rukávy jsou před břichem a přesahují přední hranu podstavce (o 2 mm u klíčenky, o 3 mm
  u figurky). Když pod nimi slicer s podpěrami „jen od podložky“ nic nepostaví, povol podpěry i od modelu. Do
  štěrbin mezi dlaněmi, předloktími a břichem dej blokátor podpěr: u figurky jsou široké jen 1 až 2 mm a podpěry
  by z nich nešly vylámat. Pod špičkami prstů podpěry nech.
- **Očko:** díra 4,5 mm stačí na kroužek do 25 mm, kuličkový řetízek nebo spojovací kroužek.
  Pro velký 30mm kroužek nastav v panelu díru 5 mm.

## Co je jinak než na skenu

- Odříznuté zbytky podlahy ze skeneru, rovné podrážky, postava stojí přesně na podstavci.
- Bílá místa na rukávech, kam skener neviděl, jsou přebarvená na barvu mikiny.
- Klíčenka je celá o 0,12 mm „přifouknutá“ (figurka o 0,05 mm), aby při 6 cm nezmizely uši a šňůrky mikiny,
  a má o 0,25 mm silnější bérce a kotníky.
- V pózách Palce nahoru a Shaka jsou přímo v póze palce o 15–25 % silnější než ve skenu (špičky až o 30–45 %),
  ostatní prsty o 10–12 % a malíčky v Shace o 25–30 %. Špička pravého palce je zkrácená asi na 55–60 %, levého na 90 %.
  Levý malíček je ve skenu zakrnělý: v Shace je proto o polovinu delší, v Palce nahoru je zkrácený a schovaný pod
  prsteníkem. Sken má prsty spíš tenčí než skutečná ruka.
- U póz s vyhlazením je na tiskovém modelu upravený přechod mezi pažemi a trupem, nejvíc o 5,5 mm u figurky Ruce na
  pásku, o 3,3 mm u Chill guy a o 2 mm u Shaky. V životní velikosti je to v podpaží až 4 cm. Postava
  v `simon_figurka.blend` vyhlazená není.
- Chill guy: ruce jsou zmenšené na 55 % a schované uvnitř boků, aby z kapes nic nekoukalo. Mikina se nad kapsami
  nenadzvedne (látka se nesimuluje), rukávy prostě mizí v okraji kapsy. Když budeš z téhle pózy dělat jinou, vrať
  rukám měřítko (kost ruky, Alt+S).
- Úsměv je dotvořený, ne naskenovaný: sken má zavřená ústa a kostra nemá kosti obličeje, takže koutky zvedá
  tvarový klíč. Při hodnotě 1 se posunou o 5,4 mm ve skutečné velikosti. Póza Chill guy má 0,8, víc přidáš posuvníkem.
- Model v životní velikosti je spojený do jednoho tělesa přes mřížku 1,5 mm, menší detaily jsou zahlazené.

## Pro pokročilé: póza skriptem a přestavění souborů

Pózy Shaka, Ruce na pásku a Chill guy jsou zapsané skriptem v `skripty/tvorba_poz/` (společné funkce jsou
v `pozlib.py`). Upravenou nebo novou pózu si vykreslíš ze složky `skripty/tvorba_poz`:

```bash
/opt/homebrew/bin/python3.12 nahled_pozy.py shaka.py
```

Ve složce `nahled` vznikne `shaka.json` (póza) a obrázky celé postavy a rukou. Skript potřebuje Python
s knihovnou Pillow. Na tomhle Macu ji má `/opt/homebrew/bin/python3.12`, systémový `python3` ne.

Aby se póza dostala do souboru Blenderu a do tisku, zkopíruj její JSON do `pozy/`, připiš ji do `pozy/pozy.json`
a ze složky `skripty` spusť postupně (druhý krok trvá jednu až tři minuty):

```bash
/Applications/Blender.app/Contents/MacOS/Blender -b --python postav_rig.py
```

```bash
/Applications/Blender.app/Contents/MacOS/Blender -b ../simon_figurka.blend --python vyrob_tisk.py
```

```bash
/opt/homebrew/bin/python3.12 sloz_nahledy.py
```

```bash
/Applications/Blender.app/Contents/MacOS/Blender -b ../simon_figurka.blend --python export_glb.py
```

Pozor: první příkaz postaví `simon_figurka.blend` znovu z původního skenu. Vlastní pózy, které sis uložil jen
tlačítkem v panelu, tím zmizí, takže si soubor nejdřív zkopíruj. Když změníš soubor v `pozy/` (nebo `parametry`
v `pozy/pozy.json`) a první příkaz vynecháš, druhý se zastaví s hláškou, že póza v souboru Blenderu neodpovídá.
Doporučené nastavení tisku pro pózu se píše do `pozy/pozy.json` pod klíč `parametry` (viz Ruce na pásku).

Soubor v životní velikosti vyrobí tenhle příkaz (jedna až dvě minuty, přepíše i řezy a díly, které sis v něm uložil):

```bash
/Applications/Blender.app/Contents/MacOS/Blender -b ../simon_figurka.blend --python zivotni_velikost.py
```

Kdybys model chtěl rozříznout ručně bez panelu: zduplikuj ho (Shift+D), v Edit Mode vyber vše (A), dej Mesh → Bisect,
protáhni řez a vlevo dole zaškrtni **Fill** a **Clear Outer**. U druhé kopie zopakuj řez se stejnými čísly a místo
Clear Outer zaškrtni **Clear Inner**.

`overit_stl.py` (nezávislá kontrola STL) potřebuje kromě numpy a scipy ještě knihovny trimesh a manifold3d, které
na tomhle Macu trvale nainstalované nejsou. Kontrola běžela v dočasném prostředí, výstupy jsou v `tisk/overeni/`.

## Co je ověřené a co ne

Ověřené:

- Všech jedenáct STL ve složce `tisk` prošlo nezávislou kontrolou: vodotěsné, z jednoho kusu, bez dutin a protínání,
  spodek rovný, očko průchozí, žádná nosná část tenčí než 0,4 mm. U každého výstupu v `tisk/overeni/` je otisk
  sha1 souboru, ke kterému patří.
- Export z panelu pro všech sedm póz v obou velikostech. U jedenácti kombinací, které jsou ve složce `tisk`, vyšel
  bajt po bajtu stejný soubor.
- Dělení modelu v životní velikosti pro deset kombinací tiskárny a výšky postavy: všechny díly se vejdou, žádný otvor
  na kolík nezasahuje do cizího dílu a postup lepení projde simulací bez chyby. K tomu posunuté, nakloněné, smazané
  a přidané řezy a jiné otvory. Díly z výchozího nastavení prošly i kontrolou v knihovnách trimesh a manifold3d:
  uzavřené, z jednoho kusu a dohromady dávají celý model.
- Oba panely jsem spustil i ve skutečném okně Blenderu, včetně vracení kroků zpět (Undo). Všechno v nich ale spouštěl
  skript, ne ruka s myší a klávesnicí.

Neověřené a slabá místa:

- **Nic jsem fyzicky nevytiskl, neslepil ani neprohnal slicerem.** Spotřeba a čas tisku jsou odhady.
- Nejslabší místa klíčenky jsou očko (drát 2,5 mm), kotníky a krk. Při páčení na klíčích se může zlomit.
- Figurky a klíčenky stojí, ale ne moc pevně: převrhnou se při náklonu o 9 až 12°.
- Palce klíčenky Palce nahoru: desetina jejich povrchu je tenčí než asi 1,25 mm, špičky jsou ještě tenčí.
  Přirozeně tenký palec by při 6 cm měl jen 0,5–0,8 mm, takže úplně přirozený být nemůže.
- Prsty klíčenky Objetí mají kolem 1 mm, ale leží na rukávu. Klíčenka Objetí visí asi o 6° nakřivo, protože očko
  sedí na nakloněné hlavě. Ostatní klíčenky jsou nakřivo nejvýš o 3°.
- U figurek jsou nejkřehčí volné prsty: malíčky Otevřené náruče a Shaky mají kolem 1 mm, úplné špičky ještě míň.
  Drobné cípy tenčí než 0,4 mm slicer vynechá, nic nenesou.
- Shaka, Otevřená náruč a Objetí (někoho) jsou připravené jen jako figurky. Jako klíčenka jdou vyexportovat,
  ale volné prsty by měly jen kolem 0,7–1 mm.
- Chill guy je z hotových póz nejodolnější: ruce jsou schované, nic netrčí. Mezi rukávy a tělem jsou úzké
  štěrbiny, které tryska u klíčenky nejspíš zalije.
- Ruce na pásku: pravá ruka leží přes levou a konečky levých prstů jsou zasunuté v mikině. U klíčenky ruce splynou
  do jednoho tvaru, jednotlivé prsty při 6 cm nepoznáš.
- Ruce na pásku, pravé přední podpaží: rukáv tam zajíždí do hrudi a zůstal po něm tenký okraj záhybu
  (u figurky asi 2 × 1 × 7 mm, tloušťka pod 0,8 mm). Vyhlazení na něj nedosáhne. Podobný záhyb má na tom místě
  i figurka Palce nahoru a model v životní velikosti. Tam jde zahladit štětcem Smooth v Sculpt Mode.
- Ruce na pásku z boku: rukávy vystupují 7 až 9 cm před břicho a ruka se v manžetě láme dolů. Kostra má krátké
  předloktí, zápěstní kloub sedí uvnitř rukávu a mikina je objemná. Zepředu a z poloprofilu to vidět není.
- Zblízka v Blenderu se u póz s rukama u těla rukávy boří do mikiny a dlaně do sebe: sken je jedna slupka, látka
  se nestlačí. Na tiskových modelech a v životní velikosti je to spojené do jednoho tělesa.
- Úsměv na malém výtisku skoro nepoznáš: koutky jsou o 3,2 mm výš ve skutečné velikosti, to je asi 0,3 mm u figurky
  a 0,1 mm u klíčenky. Vidět je hlavně na barevném modelu a v životní velikosti.
- Šikmá linka přes záda mikiny je už ve skenu, na výtisku z ní bude jemný hřebínek.
- Čtyři nejstarší pózy (Palce nahoru, obě Objetí, Otevřená náruč) vyhlazení podpaží nemají. Kde jsou paže dole,
  můžou být na výtisku drobné hřebínky. Zbavíš se jich novým exportem z panelu s vyhlazením 25.
