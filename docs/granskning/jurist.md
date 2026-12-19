# Jurist

Mål: allt ska vara lagligt och helt gratis. Inga betaltjänster, inga betalda API:er.

## Checklista för varje PR
1. Finns nya beroenden, kodare eller verktyg? Kontrollera licensen (se listan nedan) och att det är gratis.
2. Följer utdata fortfarande H.264 + AAC med ffmpegs egna kodare (`libx264`, inbyggd `aac`, `h264_nvenc`/`qsv`/`amf`)? Inget `libfdk_aac` eller annan nonfree.
3. Skickar programmet data någonstans? Då måste villkoren (`docs/VILLKOR.md`, villkorsversion) granskas om. Idag skickas inget.
4. Inga personnamn i villkor, guider eller kod. Skriv "utvecklarna". LICENSE: "Copyright (c) 2026 OL Video Maker contributors".
5. Bilder och exempel: bara påhittade data. Aldrig riktiga resultatlistor eller namn.

## Beslut (gäller tills juristen säger annat)
1. Repot är licensierat under MIT (kommersiellt bruk tillåtet, ingen "endast privat"-regel i villkoren).
2. OK utan frågor: Python, standardbiblioteket, ffmpeg via subprocess, PyInstaller, MIT/BSD/Apache/PSF/LGPL. GPL eller okänd licens kräver juristkoll.
3. Undvik: `libfdk_aac`, PyQt, betalda program, ffmpeg-binär i git, automatisk hämtning från Livelox (deras villkor förbjuder skrapning).
4. Garmins FIT SDK ska aldrig skickas med. Programmet har en egen läsare (`fitfile.py`, bara standardbiblioteket).
5. Livelox ska alltid anges som källa. Kommersiell användning av Livelox-material kräver kontakt med Livelox. Kartorna ägs av arrangören.
6. Windows-paketet med ffmpeg (GPL v3, gyan.dev) kräver: ffmpegs källkod (`ffmpeg-X.tar.xz`) ligger bredvid zip-filen i varje release, licenstexter ligger i paketet, och `KALLKOD.txt` erbjuder källkod för biblioteken.
7. Uppspelning och sammanfogning sker med ffmpegs inbyggda kodare (MJPEG, PCM, strömkopia av egna filer). Ingen codec behövs i Edge.
8. Inno Setup undviks (betalning för kommersiellt bruk). NSIS och SignPath Foundation är OK. Microsoft Store: läs avtalet och kontrollera att utgivarnamnet inte blir en privat persons namn.
9. Ansvarsfriskrivningen ska behålla "så långt som lagen tillåter" och konkreta exempel (omklädningsrum, skyddsobjekt, GDPR vid publicering).
10. Placering och namn: samtyckesrutan får inte vara förikryssad. Andra löpare visas som förnamn + initial, inget "mp". Bara användarens eget namn sparas lokalt, och det ska gå att rensa ("Glöm mitt namn"). Villkoren har eget versionsnummer: ändras punkten om namn/resultat höjs versionen.
11. Testdata: sträcktider räknas fram (`tools/readme_bilder/gen_strecktider.py`), aldrig riktiga resultatlistor, inte ens med utbytta namn. Filer härledda från riktiga listor får aldrig hamna i något publikt. Radering av gammal PR-historik via GitHub Support bedömdes onödig.
12. Hårdvarukodare: `h264_mf`, `h264_nvenc`, `h264_qsv` och `h264_amf` är OK (drivrutinen finns hos användaren).
13. ffmpeg-uppdatering (t.ex. 9.0.x): kontrollera att källkodssumman är ifylld och verifierad (GPG i CI), att röktestet stoppar nonfree/`libfdk`, och att `KALLKOD.txt` (3 års erbjudande) och licensfilerna följer med. Tcl/Tk följer inte längre med, så dess licensfiler behövs inte.
14. Klockformat (.gpx/.tcx m.fl.): läs med egen kod i standardbiblioteket. Öppna testfiler bara efter licenskoll.
15. Livelox-kredit: "Karta: Livelox" eller "Karta och sträcktider: Livelox" ska ritas i videon. README ska säga att OL Video Maker inte är kopplat till eller godkänt av Livelox.
16. Release: versions-PR ska vara godkänd av kodgranskare och jurist och mergad före taggen. Pre-release kryssas inte i (guiderna länkar till `releases/latest`).
17. Distribution: startfilen är signerad Python (Smart App Control). Inget i paketet får kräva betalning. Självinstallation från zip och NSIS är OK.
18. Skriv inga personnamn och inga riktiga resultat i PR-kommentarer eller commit-meddelanden. Repot är publikt.
