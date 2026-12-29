# Tuya Mapa vysavače

Integrace pro Home Assistant, která ukáže mapu bytu z laserového vysavače připojeného přes Tuya.
Je pro vysavače, které posílají mapu jako JSON. Ty v jiných doplňcích hlásí třeba
`Map layout version 123 is not supported`.

**Stav:** zkušební verze, vyzkoušená zatím jen na umělé mapě. Vzniká pro TESLA RoboStar iQ700.

## Co potřebuješ
- projekt na platform.tuya.com s připojeným vysavačem
- služby **IoT Core** a **Sweeping Robot Open Service** (stačí bezplatné verze)

## Instalace
1. V Tržišti (dříve HACS) přidej tento repozitář jako vlastní, kategorie *Integrace*, a nainstaluj ho.
2. Restartuj Home Assistant.
3. Nastavení → Zařízení a služby → Přidat integraci → **Tuya Mapa vysavače**.

## Jak často se mapa obnovuje
Při úklidu každých 20 sekund, jinak každých 10 minut. Odkaz na mapu se používá 50 minut,
takže běžný provoz spotřebuje asi 1 300 volání Tuya API za měsíc.

## Když se mapa neukáže
U integrace zvol ⋮ → Stáhnout diagnostiku. Soubor popisuje jen strukturu dat.
Nejsou v něm klíče, odkazy, názvy místností ani samotná mapa.

## In English
Home Assistant integration that shows the floor map of Tuya laser vacuums whose map file is JSON.
Early version, tested on an artificial map only. Needs a Tuya cloud project with IoT Core and
Sweeping Robot Open Service.

Format notes: [MotaLabs/tuya-lds-vacuum-map](https://github.com/MotaLabs/tuya-lds-vacuum-map) (MIT).
