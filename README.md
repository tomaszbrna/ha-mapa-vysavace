# Tuya Mapa vysavače

Integrace pro Home Assistant, která ukáže mapu bytu z laserového vysavače připojeného přes Tuya.
Je pro vysavače, které posílají mapu jako JSON. Ty v jiných doplňcích hlásí třeba
`Map layout version 123 is not supported`.

**Stav:** mapa funguje na TESLA RoboStar iQ700. Ovládání (od verze 0.2.0) je zkušební.

## Co umí
- mapa s místnostmi, stěnami, zakázanými zónami, dráhou a polohou vysavače
- názvy místností: u integrace zvol *Nastavit* a napiš je k číslům z mapy
- úklid vybraných místností: přepínače místností a tlačítko *Uklidit vybrané*, akce `vacuum.clean_area`
- tlačítko *Pokračovat v úklidu*: po zaseknutí nebo pauze vysavač naváže, a když úkol zapomněl, uklidí jen nedokončené místnosti
- české povely přes akci `tuya_mapa_vysavace.czech_command`, třeba „ukliď chodbu a obývák silně“
- sání, voda na mop, baterie, skutečný stav a ovládání (spustit, pauza, konec, domů, najít)

## Co potřebuješ
- projekt na platform.tuya.com s připojeným vysavačem
- služby **IoT Core** a **Sweeping Robot Open Service** (stačí bezplatné verze)

## Instalace
1. V Tržišti (dříve HACS) přidej tento repozitář jako vlastní, kategorie *Integrace*, a nainstaluj ho.
2. Restartuj Home Assistant.
3. Nastavení → Zařízení a služby → Přidat integraci → **Tuya Mapa vysavače**.

## Jak často se mapa obnovuje
Při úklidu každých 20 sekund, jinak každých 5 minut. Běžný provoz spotřebuje
zhruba 10 až 15 tisíc volání Tuya API za měsíc, bezplatný limit IoT Core je 26 tisíc.

## Když se mapa neukáže
U integrace zvol ⋮ → Stáhnout diagnostiku. Soubor popisuje jen strukturu dat.
Nejsou v něm klíče, odkazy, názvy místností ani samotná mapa.

## In English
Home Assistant integration that shows the floor map of Tuya laser vacuums whose map file is JSON.
Also adds suction, mop water, battery and vacuum controls. Works with TESLA RoboStar iQ700. Needs a Tuya cloud project with IoT Core and
Sweeping Robot Open Service.

Format notes: [MotaLabs/tuya-lds-vacuum-map](https://github.com/MotaLabs/tuya-lds-vacuum-map) (MIT).

Font in the map: DejaVu Sans Bold (dejavu-fonts.github.io, free license).
