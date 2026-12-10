# Osvežitev in dodajanje podatkov

Delaj v korenu repozitorija z okoljem iz [README](README.md). Datoteke v `data/processed` nastanejo iz vhodov. Zvezki berejo občinski nabor in shranjene referenčne tabele.

## Zaporedje osveževanja

```powershell
.\.venv\Scripts\python.exe astat_tourism.py
.\.venv\Scripts\python.exe bfs_tourism.py
.\.venv\Scripts\python.exe -m mos.sources --refresh
.\.venv\Scripts\python.exe -m mos.run_notebooks 01
.\.venv\Scripts\python.exe -m mos.geography
.\.venv\Scripts\python.exe -m mos.weather_source
.\.venv\Scripts\python.exe -m mos.extension_sources
.\.venv\Scripts\python.exe -m mos.run_notebooks
```

`mos.sources` prenese uradni avstrijski in švicarski seštevek, občinske tabele Land Tirol ter švicarsko in južnotirolsko zgodovino. `--refresh` obnovi zunanje vhode. Brez zastavice ponovno uporabi predpomnilnik v `data/.cache`. Pri revizijah BFS izrecno določi interval, na primer `bfs_tourism.py --refresh 2025-01 2025-12`. Prenosnik ohrani že shranjeni mesec, če strežnik pri ponovnem prevzemu ne vrne podatkov. Če se spremeni šifrant občin BFS, posodobi še ustrezne pare imen in uradnih kod v `bfs_communes.csv`. Sedanje občinsko območje znotraj primerjalnih let je referencirano na 2025.

`mos.geography` poveže občine s šiframi GISCO in GEOSTAT ter izračuna prostorski presek in referenčne točke. Možnost `--refresh` znova prenese vire. Za zadnjo razpoložljivo geometrijo smučišč pri ponovitvi uporabimo predpomnilnik, zato ohranimo enako razmejitev. Po spremembi prostorskega ključa osveži vremensko tabelo.

`mos.weather_source` bere samo izreze javnih datotek na časovnem oknu 2013–2025. Prvi prenos je daljši. Program sproti shranjuje manjše izreze v `data/.cache/weather_chunks`, tako da lahko ob prekinitvi nadaljuje ob naslednjem zagonu. Paketi omfiles, s3fs in truststore so potrebni pri osveževanju vremenskih vhodov.

## Osvežitev razširjenih analiz

Ukaz `.\.venv\Scripts\python.exe -m mos.extension_sources --refresh` osveži uradne izpise Eurostata, Salzburga in Vorarlberga ter GISCO 2024 in mejo Alpske konvencije 2025. Za ponovno izdelavo iz shranjenih vhodov izpusti zastavico `--refresh`. Z razširitvijo se posodobijo zvezki 02, 06 in 07.

Eurostatovi podatki o prihodih in prenočitvah se spojijo po šifri območja in obdobju. Ohranjamo izvorne oznake ocen in zaupnosti. Zvezek 02 bere celotno zgodovino. Zvezka 06 in 07 poravnata podatke s koledarjem 2013–2025. Manjkajoče vrednosti so prazne in letna vsota mesečnega niza zahteva 12 objavljenih mesecev.

Od PROJEKT1 uporabljamo zasnovo popisa alpskih občin, uradna regionalna vira Salzburga in Vorarlberga, pregled štirih avstrijskih dežel in Trentina ter občinske grafe s parno primerjavo sezon. Geografsko pokritost izračunamo s prostorskim presekom v EPSG:3035. Občinske vrste povežemo z uradno šifro brez popravljanja imen.

## Občinski izvoz Statistik Austria ali drug uradni vir

Normalizirani avstrijski izvoz shrani v `data/reference/statat_municipal.csv.gz`. Vsebovati mora stolpce `country`, `source`, `scope`, `muni_id`, `muni_name`, `region`, `date`, `arrivals`, `overnights`, `beds`. Uporabi `AT`, `STATAT_MUNICIPAL` in `hotel` za hotelske vrstice. Nezabeležene vrednosti pusti prazne. Zabeleži definicijo hotelske kategorije, obdobje, izdajo in točen naslov vira. Po gradnji občinske tabele primerjalni izbor zahteva podatek o prenočitvah v vseh 156 mesecih. Ko zamenjaš vir, ponovno zgradi geografski ključ in vremenske izreze.

Uradno šifro občine ohrani kot niz, tudi pri vodilnih ničlah. Datumi so prvi dan meseca. Skupne regijske in državne vsote sodijo v `area_monthly.csv` z enoličnim ključem `(country, area_id, scope, date)`. Vire, ki se geografsko prekrivajo, izberi po imenovanem viru pred agregacijo. ASTAT in ISTAT za Južno Tirolsko sta primer takega prekrivanja.

## Shranjene tabele

| Datoteka | Raven |
| --- | --- |
| `data/processed/tourism_monthly.csv` | Občina × mesec × vir × kategorija. |
| `data/reference/area_monthly.csv` | Država oziroma regija × mesec × kategorija, uradne vsote. |
| `data/reference/area_historical_annual.csv` | Zgodovinske letne vsote z oznako vira. |
| `data/reference/municipal_geography.csv` | Občina, delež površine v Alpah, lokacija, višina, blok in izbrano smučišče. |
| `data/reference/weather_monthly.csv.gz` | Občina × mesec, vremenske mere, pokritost, celice in višinski odmik celice za sneg. |
| `data/reference/swiss_origin_weather.csv` | Referenčno švicarsko mesto × mesec, temperatura in število vročih dni. |
| `data/reference/snow_station_check.csv` | Postaja × mesec, primerjava snežnih dni in število opazovanih dni. |
| `data/reference/eurostat_hotel_monthly.csv` | Država × mesec, hoteli in podobne nastanitve I55.1. |
| `data/reference/eurostat_hotel_regions.csv` | Regija NUTS 2 × leto, hotelirstvo I55.1. |
| `data/reference/austria_extra_municipal.csv.gz` | Salzburg in Vorarlberg, občina × mesec, poročane nastanitve. |
| `data/reference/alpine_inventory.csv.gz` | Občine s presekom z mejo, delež površine, točka znotraj preseka in geografski vir. |

Ob preverjanju osvežitve primerjaj letne seštevke z uradnimi objavami, pokritost po občinah in mesecih ter prostorska ujemanja. Za napovedovanje podaj učni koledar v `coverage_sample` in vremenske lastnosti omeji na tiste, ki so bile dejansko dosegljive ob napovedi.
