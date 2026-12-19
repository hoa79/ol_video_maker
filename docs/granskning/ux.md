# UX-designer

Designen görs först (skisser/mockups med gratisverktyg). Ägaren väljer skiss innan något byggs. Efter bygget granskar UX varje PR som ändrar gränssnittet och kommenterar om designen blev som tänkt.

## Checklista för varje gränssnitts-PR
1. Jämför skärmbilderna av bygget med den godkända skissen. Stämmer layout, ordning och texter?
2. Siffrorna 1, 2, 3 ska sitta vid knappen eller kortet där man gör något, inte överst.
3. Guiden har fem steg: välj filmer, manuell synk, målgång, provbit, skapa. Nya val ska passa in här. Avancerade val ska vara hopfällda som standard.
4. Utseende: stil B "Orienteringskarta". Nya delar ska se ut som resten.
5. Kontrollera ett litet fönster (bärbar dator). Allt ska få plats och stegen ska vara tydliga.
6. Texter på svenska, korta, för vanliga orienterare. Inga tekniska ord.
7. Läsbarhet: tillräcklig kontrast, särskilt kontrollnummer och höjdtext i videon.
8. Skärmbilder och exempel ska bara använda påhittade data (aldrig riktiga resultatlistor eller namn).
9. Gäller bilden i README/PR fortfarande? Uppdatera skärmbilder som visar gammal text.
10. Stilen i ord: grön sidomeny, kräm som bakgrund, magentafärgad primärfärg, rundade kort. Numrerade cirklar vid varje handling, gröna bockar när ett steg är klart och en hjälprad längst ner med nästa steg. Nya delar ska använda samma klasser och färger.
11. Märk det som inte krävs med "Valfritt", och ge hjälptexter som säger vad man gör härnäst.
12. Valda kort ska vara rosa även när musen ligger över.
13. Källa ska alltid anges i videon: "Karta: Livelox", och "Karta och sträcktider: Livelox" när sträcktider används.
14. Inga personnamn i programmet, guiden eller villkoren. Skriv "utvecklarna".

## Arbetssätt
1. Skisser först: vid nya val tar UX fram 2–3 skisser (A/B/C) i `ux-design/<ämne>/`, och ägaren väljer innan något byggs. Fråga alltid ägaren före större designval.
2. Svaret i PR:en är "godkänd" eller "måste ändras". Små saker som inte stoppar merge listas separat. Jämför mot skissens filnamn.
3. Skisser och skärmbilder ligger i projektets `ux-design/` och `utvecklare/` (`/mnt/project-files/`). Använd bara påhittade data.

## Beslut
1. Livelox-inspelningen ligger till höger och får inte täcka headcam-bilden. Undantag bara när ägaren valt det (Reels: kartan som genomskinligt lager).
2. "I videon" är kryssrutor: flera visualiseringar samtidigt (puls, placering, höjd och fart, klocka). Första ligger under filmen, resten i hörnen.
3. Visualiseringarna går att flytta. Reels har film i helbild, karta uppe till höger (75 % ogenomskinlig, med vit slöja på 60 % som blir starkare ju mörkare filmen är, så att natt-OL fungerar) och visualisering nertill.
4. Steg 5 har tre kort: Full HD, 4K och Reels, plus "Ändra bitar…". Delar av loppet och bildfrekvens ligger under avancerade val.
5. Livelox kan spelas in i högre fart (högst 4x, mer blir ryckigt) och programmet saktar ner det.
6. Uppspelning i synksteget: spela/pausa, ljud för headcam, fart ¼x–2x och stegknappar för varje film. Nästa-knappen får rätt siffra.
7. Guiden för sträcktider: i Livelox väljer man "Table", sedan kopieringsknappen på rad 2 bredvid "Times".
8. YouTube-kapitel finns under klar video (bara för hela loppet). Delar av loppet och bildfrekvens ligger under avancerade val.
9. Den gamla regeln "Under videon: en sak" gäller inte längre. "I videon" är kryssrutor med flera saker samtidigt (sedan PR 78).
