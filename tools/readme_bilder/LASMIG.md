# Bilderna på framsidan (README)

Bilderna i `docs/bilder/` tas i det riktiga programmet med påhittade demofiler. Allt är
påhittat: skogsfilmen och orienteringskartan ritas av skripten, klockfilen räknas fram och
sträcktiderna (bana, längder, tider och namn) räknas fram av `gen_strecktider.py`. Inga riktiga personer, kartor eller filmer används.

1. `python tools/readme_bilder/gen_strecktider.py tools/readme_bilder/strecktider_paahittade.tsv`
   skriver sträcktiderna (filen finns redan i repot).
2. `python tools/readme_bilder/gen_map.py <mapp> tools/readme_bilder/strecktider_paahittade.tsv`
   ritar kartan och banan.
3. `python tools/readme_bilder/gen_media.py <mapp> forest livelox fit` gör headcam-filmen
   (GS010042.MP4 och GS020042.MP4), kartinspelningen och `Morning_Run.fit` (tar ett par minuter).
4. `DEMO=<mapp> node tools/readme_bilder/shots.js` startar programmet, går igenom stegen med
   Playwright och sparar bilderna i `<mapp>/shots`. Sökvägar visas som `C:\Users\Orienterare\Videos`.

Använd aldrig en riktig resultatlista, inte heller med utbytta namn.

Kräver numpy och Pillow (bara för skripten, inte för programmet), ffmpeg och Playwright.
Bilden av steg 5 visar läget "Videon är klar" utan att hela videon skapas.
