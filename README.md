# MOS · Turizem v alpskih državah in regijah

Projekt primerja prihode, prenočitve, dolžino bivanja in sezonskost v alpskih državah in regijah. Z razširitvijo iz PROJEKT1 vključuje Francijo, Nemčijo, Slovenijo in Lihtenštajn, Trentino ter dodatne avstrijske regije. Skupne analize uporabljajo januar 2013–december 2025, posamični pregledi pa celotno zgodovino svojega vira.

## Analize

| Zvezek | Vsebina |
| --- | --- |
| [01 · Priprava](notebooks/01_build_dataset.ipynb) | Gradnja občinske tabele, enoličnost ključev, pokritost in ločitev Južne Tirolske od ISTAT. |
| [02 · Posamični pregledi](notebooks/02_osnovne_vizualizacije.ipynb) | Sedem mesečnih pregledov, celotni letni niz Trentina ter starejši letni podatki Švice in Južne Tirolske. |
| [03 · Skupna primerjava](notebooks/03_teden5_vizualizacije.ipynb) | Uradni hotelski seštevki, zemljevid, pokritost, alpski trendi, alpski hotelski indeks in občutljivost na višinske pragove. |
| [04 · Sezonskost in hipoteze](notebooks/04_teden6_hipoteze.ipynb) | Sezonskost, Gini in občinske hipoteze za Švico in Južno Tirolsko. |
| [05 · Vreme in alpski turizem](notebooks/05_vreme_in_alpski_turizem.ipynb) | Mesečni spoj, preverjanje snega ob postajah, zimski model in švicarski preizkus junijske vročine. |
| [06 · Hotelski turizem v šestih državah](notebooks/06_hotelski_turizem_po_drzavah.ipynb) | Nacionalna primerjava kategorije I55.1, skupni kazalniki, indeks in mesečni deleži. |
| [07 · Alpski lok, regije in sezonskost](notebooks/07_alpski_lok_in_regije.ipynb) | Zemljevid osmih držav, hotelski trendi v 15 regijah, sezonskost avstrijskih občin ter parna primerjava zime in poletja. |

## Pokritost izvornega občinskega in vremenskega vzorca

| Območje | Uradni posamični niz | Občinski niz za alpsko primerjavo |
| --- | --- | --- |
| Švica | Hotelski sektor HESTA od januarja 2005. Letna zgodovina BFS 1934–2003 ima po ponovni uvedbi statistike leta 2005 ločen niz. | Izbrane občine BFS od januarja 2013. Hotelski sektor vključuje hotele in zdraviliške nastanitve. |
| Avstrija | Vse nastanitve od novembra 1973. Hotelski seštevki uporabljajo kategorije BBTR-01, 02 in 03 iz vseh devetih zveznih dežel. | Land Tirol, 277 občin od leta 2000, vse nastanitve. |
| Južna Tirolska | ASTAT, vse nastanitve od januarja 1959 in zgodovinski letni podatki od 1950. Regionalni hotelski niz je od leta 2005. | ASTAT kategorija A za občine 021xxx. Kategorija zajema hotelske in sorodne obrate, tudi penzione in rezidence. |

Občinsko primerjavo Avstrije omejuje odprti vir na Tirolsko in na vse nastanitve. Pregled celotne Avstrije in skupna primerjava uradnih hotelskih vsot imata nacionalno pokritost. V H2 upoštevamo samo občinske skupine z enakim obsegom nastanitev. Celovit avstrijski občinski hotelski izvoz je mogoče priključiti po [navodilih](DODAJANJE_PODATKOV.md). Statistik Austria podrobno avtomatizirano uporabo STATcube veže na naročnino.

## Pokritost razširitve iz PROJEKT1

Mesečni hotelski podatki Eurostat za šest držav vključujejo domače in tuje goste. V obdobju 2013–2025 je za vsako državo objavljenih 156 mesecev prenočitev. Za Francijo je decembra 2020 podatek o prihodih zaupen. Avstrija, Švica, Francija, Nemčija, Slovenija in Lihtenštajn so prikazani v nacionalnem obsegu.

Regijski podatki merijo prihode in prenočitve v celih regijah NUTS 2. Južna Tirolska (ITH1) in Trentino (ITH2) imata ločeni seriji. Štajerska, Salzburg, Tirolska in Vorarlberg so zajeti na ravni dežel. Za avstrijski občinski sezonski prikaz so na voljo Tirolska, Salzburg in Vorarlberg. Regijski rezultati uporabljajo objavljena leta in na grafih pokažejo vrzeli.

Zemljevid širšega alpskega loka vključuje vseh osem držav Alpske konvencije in Monako prikaže v geografskem obsegu. Občinski vremenski modeli uporabljajo pokritost Tirolske, Švice in Južne Tirolske iz zvezka 05.

## Pravila analize

- Turistični ključ je država, vir, kategorija nastanitev, uradna šifra občine in prvi dan meseca. ASTAT in ISTAT se v Južni Tirolski prekrivata. ISTAT uporabimo za kontrolo na enakem območju in kategoriji.
- Primerjava pričakuje 156 zaporednih mesecev na območje. Mesečno pokritost ocenimo glede na fiksni koledar. Pri izboru občin zahtevamo vsaj 95 % opazovanih mesecev izven 2020–2021. Manjkajoči meseci se izrišejo kot vrzeli, delne vsote so označene. Občinski Gini in sezonske vsote zahtevajo popolne mesece. Napovedno vrednotenje zahteva časovne razreze, izbor in kalibracijo samo na učnem delu ter informacije, ki so ob napovedi že na voljo.
- Alpski izbor uporablja vsaj 5-odstotni prostorski presek občine z mejo Alpske konvencije 2025. Delež je analitična odločitev proti stikom in ozkim geometrijskim prekrivanjem. EU-geometrije so iz GISCO 2024, švicarske iz BFS GEOSTAT 2025. To je fiksna prostorska razmejitev za zgodovinsko analizo. Višina Švice je uradna referenčna višina občine. Za Avstrijo in Južno Tirolsko je višina referenčne točke znotraj poligona iz Copernicus GLO-90. Točka v poligonu je prostorski približek in je lahko oddaljena od glavnega naselja.
- Urna temperatura in sneg sta iz ERA5-Land (0,1°), padavine iz ERA5 (0,25°). Dnevi so po UTC. Sneg je prostorsko vezan na reprezentativno točko največjega kartiranega delujočega smučišča, ki seka alpski del občine. Temperatura in padavine sta vezani na referenčno točko občine. Prag 10 cm pomeni dnevno povprečje naravne snežne odeje. Mrežna reanaliza pri tej ločljivosti lahko močno odstopa od razmer na smučišču.
- Vremenski modeli so opazovalni. Zimsko oceno omejimo na občine s kartiranim smučiščem in višinskim odmikom do 600 m, s kontrolama do 300 m in brez reza. Junijska analiza uporablja prenočitve domačih gostov BFS in najbližje od sedmih švicarskih nižinskih mest kot približek izvorne izpostavljenosti.

## Ponovitev

Potrebujemo Python 3.12 ali novejši. Shranjeni vhodi omogočajo ponovitev zvezkov brez prenosa zunanjih podatkov.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m ipykernel install --user --name mosprojekt --display-name 'Python (MOSProjekt)'
.\.venv\Scripts\python.exe -m mos.run_notebooks
```

Kontrole lahko ponoviš z ukazom `python -m unittest discover -s tests`. V Jupyterju ali VS Code izberi jedro **Python (MOSProjekt)**. Če je zvezek že odprt, po zamenjavi jedra znova zaženi njegove celice. Za osvežitev uradnih virov in vremenskih tabel glej [navodila za dodajanje podatkov](DODAJANJE_PODATKOV.md). Tedenska poročila so zgodovinski zapisi razvoja.

## Podatkovni viri in atribucija

- Turizem · [BFS HESTA](https://www.pxweb.bfs.admin.ch/pxweb/en/px-x-1003020000_102/px-x-1003020000_102/px-x-1003020000_102.px), [BFS zgodovinska tabela 5.2](https://dam-api.bfs.admin.ch/hub/api/dam/assets/347606/master#page=38), [Statistik Austria, CC BY 4.0](https://data.statistik.gv.at/web/meta.jsp?dataset=OGD_touextsai_Tour_UA_1), [Land Tirol, občine po mesecih](https://statistik.tirol.gv.at/homepage/tourismus/ank_nacht_mon/index.html), [ASTAT, zgodovina in občinske tabele](https://astat.provinz.bz.it/de/publikationen/zeitreihe-zum-tourismus-und-gemeindetabellen-1950-2025), [ISTAT](https://www.istat.it/comunicato-stampa/i-flussi-turistici-anno-2024/).
- Razširitev · [Eurostat, mesečne prenočitve](https://ec.europa.eu/eurostat/databrowser/view/tour_occ_nim/default/table?lang=en), [mesečni prihodi](https://ec.europa.eu/eurostat/databrowser/view/tour_occ_arm/default/table?lang=en), [regionalne prenočitve](https://ec.europa.eu/eurostat/databrowser/view/tour_occ_nin2/default/table?lang=en), [regionalni prihodi](https://ec.europa.eu/eurostat/databrowser/view/tour_occ_arn2/default/table?lang=en), [Land Salzburg](https://www.salzburg.gv.at/themen/statistik/statistik-themen/statistik-th-tourismus), [Land Vorarlberg](https://www.data.gv.at/katalog/dataset/88472b80-92c8-452b-b2b4-b417e97349bb).
- Prostorski podatki · [Alpska konvencija](https://www.alpconv.org/en/home/organisation/contracting-parties/), [© EuroGeographics / Eurostat GISCO 2024](https://ec.europa.eu/eurostat/web/gisco/geodata/statistical-units/local-administrative-units), [BFS GEOSTAT 2025](https://statistik.admin.ch/en/asset/34367751), [Copernicus GLO-90](https://open-meteo.com/en/docs/elevation-api). Podatki o smučiščih so iz [OpenSkiData / OpenSkiMap.org](https://openskidata.org/), © OpenStreetMap contributors (ODbL), Skimap.org, Who’s On First in © Mapterhorn. Izpeljani smučarski atributi ohranijo pogoje ODbL.
- Vreme · [Copernicus ERA5-Land](https://cds.climate.copernicus.eu/datasets/reanalysis-era5-land), [ERA5](https://cds.climate.copernicus.eu/datasets/reanalysis-era5-single-levels), [Open-Meteo Open Data](https://github.com/open-meteo/open-data) in [NOAA GHCN-D](https://www.ncei.noaa.gov/products/land-based-station/global-historical-climatology-network-daily).
