# Guide: Gör en YouTube-video av ditt orienteringslopp

Guiden har tre delar:

- **Del A:** Hämta och starta programmet (görs en gång).
- **Del B:** Spela in Livelox på skärmen i Windows.
- **Del C:** Gör videon.

Allt i guiden är gratis.

---

## Del A: Hämta programmet (görs en gång)

Här är en kort version. Den utförliga [installationsguiden](INSTALLERA.md) (även
**Installationsguide.html** i programmets mapp) visar varje steg och vad du gör om något krånglar.

1. Ladda ner zip-filen **OL_Video_Maker_..._windows.zip** från den senaste versionen:
   **https://github.com/hoa79/ol_video_maker/releases/latest**
   (eller använd länken eller filen du har fått av en kompis).
   Ladda **inte** ner "Source code". De filerna går inte att starta.
2. Högerklicka på zip-filen, välj **Extrahera alla** och klicka på **Extrahera**.
   Programmet fungerar inte om du startar det direkt inifrån zip-filen.
3. Öppna den uppackade mappen **OL Video Maker** och dubbelklicka på **OL Video Maker.exe**.
4. Första gången kan Windows visa en blå ruta med texten **"Windows skyddade datorn"**.
   Klicka på **Mer information** och sedan på **Kör ändå**.

   > Rutan visas för att programmet är nytt och inte har en köpt digital signatur.
   > Programmet är gratis och öppen källkod. Du behöver bara göra detta en gång.
5. Första gången visas programmets villkor. Läs dem, kryssa i **Jag har läst villkoren och
   godkänner dem** och klicka på **Godkänn och fortsätt**. Villkoren finns också i
   [VILLKOR.md](VILLKOR.md) och i **Villkor.html** i programmets mapp.
6. Vill du ha programmet på skrivbordet? Högerklicka på **OL Video Maker.exe** och välj
   **Skicka till** och sedan **Skrivbord (skapa genväg)**.

Python och ffmpeg följer med i mappen, så du behöver inte installera något annat.

### Om Windows spärrar ffmpeg

Windows 11 har ett skydd som heter **Smart appkontroll**. Det stoppar program som Microsoft inte
känner igen. Säger OL Video Maker att **"Windows spärrade programmet ffmpeg.exe"**, gör så här:

1. Kontrollera att du har packat upp hela zip-filen och att mappen **ffmpeg** finns i mappen
   **OL Video Maker**.
2. Starta om datorn och prova igen. Ibland känner Windows igen programmet efter en stund.
3. Fungerar det fortfarande inte, kontakta den som gav dig programmet och berätta vilket
   meddelande du fick.

Stäng **inte** av Smart appkontroll. Det skyddar din dator.

> **För dig som kör från källkoden:** installera Python från python.org (kryssa i
> "Add python.exe to PATH"), kör `winget install Gyan.FFmpeg` i ett cmd-fönster, starta om
> datorn och dubbelklicka på `Starta_OL_Video_Maker.bat`.

---

## Del B: Spela in Livelox på skärmen

Livelox-uppspelningen spelas in medan den spelas upp i webbläsaren. Programmet hämtar
aldrig något från Livelox automatiskt, du spelar själv in det du ser på skärmen.

Du gör det i nio steg. Samma steg finns i programmet under länken
**Hur spelar jag in Livelox?** i steg 1.

### Med Klippverktyget (Windows 11)

Steg 1–3 gör du i Livelox, steg 4–9 i Windows.

1. **Välj löparen** som ska visas. Kryssa i dig själv i listan **Participants**.
   Vill du visa flera? Kryssa i dem också.

    ![Listan Participants i Livelox](livelox_deltagare.png)

2. **Välj uppspelningshastighet 4x.** Reglaget längst ner står på 1x från början (som på
   bilden). Dra det åt höger tills det står 4x.
   Då tar inspelningen bara en fjärdedel av tiden. Programmet saktar sedan ner kartan så att
   den går i takt med headcam-filmen. (Spelar du in i 1x blir kartan mjukast, men det tar lika
   lång tid som loppet. 8x går ännu fortare, men kartan rör sig lite ryckigare.)

    ![Reglaget för hastighet, här på 1x](livelox_hastighet.png)

3. **Välj Follow selected participant.** Klicka på knappen uppe till vänster på kartan och
   välj det nedersta alternativet. Då följer kartan med dig hela loppet.

    ![Menyn för att följa löpare](livelox_folj.png)

4. **Öppna skärminspelningen.** Tryck **Windows-tangenten + Shift + S**. Klippverktyget öppnas.
5. **Välj Video** (kameran) och dra en **smal, hög rektangel** över kartan. Den ska täcka hela
   sträckan från start till kontroll 1.
    - Rekommenderad storlek: **640 × 1080 pixlar** (bredd × höjd). Klippverktyget visar
      storleken medan du drar.
    - Kartan visas i en kolumn till höger i videon som är 640 × 1080 pixlar på YouTube
      (Full HD). Spelar du in lika stort blir kartan skarp.
    - Får rektangeln inte plats på skärmen? Tryck **F11** så att webbläsaren fyller hela
      skärmen, eller välj **540 × 900**. Då förstoras kartan lite och blir något suddigare.
    - Gör du video i 4K och har en 4K-skärm kan du välja **1280 × 2160**.
    - Zooma in i Livelox så att kartan syns tydligt, men så att din längsta sträcka får plats
      i rektangeln.
6. **Starta videoinspelningen.** Klicka på **Starta** i Klippverktyget.
7. **Starta uppspelningen i Livelox.** Klicka på play-knappen.

8. **Vänta tills hela banan är klar.** I 4x tar det en fjärdedel av tiden för ditt lopp, till
   exempel 15 minuter för ett lopp på en timme. Koka kaffe så länge!
9. **Stoppa inspelningen** när du har gått i mål på kartan. Windows sparar filmen i mappen
   **Skärminspelningar** under **Videoklipp**. Välj sedan den filen i steg 1 i programmet.

*Skärmbilder: Livelox. Namnen i deltagarlistan är påhittade.*

### Med Xbox Game Bar (Windows 10 och 11)

Gör först steg 1–3 ovan i Livelox.

1. Gör webbläsarfönstret smalt (ungefär hälften av skärmens bredd), så att kartan blir smal och hög.
2. Tryck **Windows-tangenten + Alt + R** för att starta inspelningen.
3. Starta uppspelningen i Livelox.
4. Tryck **Windows-tangenten + Alt + R** igen för att stoppa.
5. Filen hamnar i mappen **Videoklipp\Captures**. (Hittar du den inte, öppna Xbox Game Bar
   med **Windows-tangenten + G** och klicka på **Visa mina inspelningar**.)

> Game Bar spelar in hela webbläsarfönstret. Det fungerar, men kartan blir mindre i videon än om du spelar in bara kartan med Klippverktyget.

---


## Del C: Gör videon

Programmet leder dig genom fem steg. I sista steget väljer du om du vill ha en video för
YouTube (Full HD eller 4K) eller en kort video för mobilen (Reels). Till vänster i fönstret ser du alltid vilket steg du är på.
Du kan alltid klicka på **Tillbaka** och ändra.

1. Kopiera filerna från din GoPro till datorn. Ett långt lopp kan vara uppdelat i flera filer
   (till exempel `GS010123.MP4` och `GS020123.MP4`). Ta med alla.
2. Starta **OL Video Maker**.
3. **Steg 1, Välj filmer:**
   1. Klicka på **Välj headcam-film…** och välj din GoPro-fil. Är loppet uppdelat i flera
      filer, håll ner **Ctrl** och klicka på alla.
   2. Klicka på **Välj Livelox-inspelning…** och välj filen du spelade in (Del B).
      Har du inte spelat in än? Klicka på länken **Hur spelar jag in Livelox?** i programmet.
   3. **Hastighet i Livelox:** Under Livelox-filmen gissar programmet vilken hastighet
      (1x, 2x, 4x, 8x eller 16x) du spelade in i, utifrån hur lång inspelningen är jämfört
      med headcam-filmen. Stämmer det inte? Klicka på rätt hastighet.
   4. **I videon (frivilligt):** Kryssa i en eller flera av **Puls**, **Höjd och fart**,
      **Placering** och **Klocka**. Från början är inget ikryssat. Den första du kryssar i
      hamnar i fältet under headcam-bilden, de andra uppe i hörnen ovanför filmen. Du kan
      flytta dem i steg 4.
      - **Puls:** Klicka på **Välj fil från klockan…** och välj filen (se **Hämta
        filen från Garmin** nedan). Du kan välja zip-filen direkt.
      - **Höjd och fart:** Klicka på **Välj fil från klockan…** och välj samma sorts fil
        som för pulsen. Den behöver inte ha puls. Videon visar
        höjdkurvan, färgad efter farten: blå när det går långsamt, röd när det går snabbt.
        En liten löpare springer längs kurvan, fortare ju snabbare du springer. Klockan
        behöver ha haft GPS på under loppet.
      - **Placering:** Du klistrar in sträcktiderna från Livelox på nästa sida (se
        **Visa placeringen under loppet** nedan).
      - **Klocka:** En klocka visar tiden sedan start. Den räknar från starten du markerar
        i steg 2 och blir grön och stannar vid målgången i steg 3. Ingen fil behövs.
   5. Klicka på **Nästa**.
4. **Steg 2, Synka starten:** Nu ser du båda filmerna bredvid varandra.
   1. Är headcam-bilden upp och ner? Kryssa i **Vänd bilden**. Bilden vänds
      då också i den färdiga videon.
   2. Dra reglaget under headcam-bilden till strax före **starten**, när du springer iväg.
   3. Klicka på den runda knappen **▶** för att spela filmen. Med **🔊 Ljud på** hör du
      startsignalen. Välj **½x** eller **¼x** om du vill spela långsammare. Klicka på **❚❚**
      (eller tryck på mellanslag) för att pausa.
   4. Finjustera med knapparna **10 s**, **1 s** och **bild** (en bildruta i taget).
      Du kan också klicka på bilden och använda piltangenterna. Maximera fönstret om du vill
      ha större bilder.
   5. Klicka på den stora lila knappen **Starten är här** under headcam-bilden. Knappen blir
      grön med en bock när starten är markerad.
   6. Gör samma sak i Livelox-bilden: spela eller dra reglaget till ögonblicket när din prick
      börjar röra sig och klicka på **Starten är här**.
   7. Kontrollera (frivilligt) i ruta 3: klicka på **▶ Spela båda från starten**. Båda filmerna
      spelas samtidigt från strax före starten, Livelox i rätt fart. Ser det fel ut? Pausa och
      klicka på **Starten är här** igen där det är fel.
   8. Klicka på **Nästa**.
   9. **Synka pulsen** eller **Synka farten** (bara om du valde **Puls** eller **Höjd och
      fart**): Klockan vet inte var filmen börjar, så du visar programmet var loppet startar.
      Valde du **Puls** ser du pulsen. Valde du **Höjd och fart** ser du farten, färgad som i
      videon.
      1. Programmet har redan flyttat den lila linjen dit pulsen börjar stiga brant (eller
         dit farten ökar tydligt). Till höger ser du headcam-bilden från starten du markerade.
      2. Flytta linjen om det behövs: dra i kurvan eller använd knapparna
         **1 min**, **10 s** och **1 s**.
      3. Klicka på **Starten är här**. Knappen blir grön med en bock.
      4. Klicka på **Nästa**. Det gör inget om det skiljer några sekunder. Du ser resultatet i
         provvideon i steg 4.
5. **Steg 3, Välj målgång (frivilligt):** Dra reglaget till målgången och klicka på
   **Målgång är här**. Vill du ha med allt, klicka bara på **Nästa**. (Har du redan valt ett
   slut kan du klicka på **Ta med hela filmen**.) Videon fortsätter 5 sekunder efter
   målgången, så att man hinner se klockan stanna.
6. **Steg 4, Titta på provbit:**
   1. Dra reglaget och titta på några ställen i loppet. Kartan till höger ska visa var du är.
   2. Välj **Starten** och klicka på **Gör provvideo** för att se 20 sekunder med rörelse och ljud.
      Provvideon öppnas i din vanliga videospelare.
   3. Ligger kartan **efter** filmen? Klicka på knapparna vid **Kartan ligger efter**.
      Ligger den **före**? Använd knapparna vid **före**.
   4. Välj **Slutet**, klicka på **Gör provvideo** och kontrollera att det stämmer även i slutet.
      Stämmer det i början men inte i slutet, är troligen fel hastighet vald i steg 1. Gå
      tillbaka till steg 1 och klicka på den hastighet du valde i Livelox.
   5. Vill du ha större headcam-bild? Dra reglaget **Kartans bredd** åt vänster. Kartan blir
      smalare och headcam-bilden större. Kartan täcker aldrig headcam-bilden.
   6. Har du kryssat i puls, placering, höjd och fart eller klocka i steg 1, kan du flytta
      dem dit du vill i videon (rutan **I videon** till höger). Bakgrunden är genomskinlig, så
      filmen syns runt kurvor och siffror.
      1. Har du valt flera saker: klicka på den du vill ändra, i bilden eller på knapparna
         i rutan **I videon**. Den valda har små fyrkanter i kanterna.
      2. **Dra rutan** med den streckade kanten i bilden dit du vill ha den. Den fastnar mot
         filmens och kartans kanter.
      3. Ändra storleken genom att dra i en kant eller ett hörn, eller med reglagen **Bredd**
         och **Höjd**. Bredd och höjd ändras var för sig, så du kan passa in flera saker
         bredvid varandra. Bredden gör kurvan längre, höjden gör allt större.
      4. Snabbval: **Uppe vänster** och **Uppe höger** lägger rutan i ett hörn. **Nertill**
         lägger den i fältet under filmen (det som låg där flyttas upp i ett hörn).
         **Återställ alla** lägger tillbaka allt där det låg från början.
      5. Gör en provvideo och titta på hur det ser ut.
   7. Klicka på **Nästa**.
7. **Steg 5, Skapa videon:**
   1. Välj **Full HD**, **4K** eller **Reels för mobilen**. På valen står ungefär hur lång tid
      det tar på din dator (tiden räknas ut medan du tittar på sidan). Full HD räcker för de
      flesta. 4K blir skarpare men tar längre tid och ger en större fil. Reels är en kort
      video för mobilen, se **Kort video för mobilen (Reels)** nedan.
      Filmar kameran med 50 eller 60 bilder per sekund visas två val under 4K: **Mjukast**
      (kamerans bilder per sekund) och **Snabbare** (hälften, till exempel 30). Bredvid står hur
      lång tid de tar. Snabbare går ungefär 1,5 till 2 gånger så fort, men snabba rörelser blir
      lite mindre mjuka.
   2. Kontrollera var videon sparas. Klicka på **Ändra…** om du vill spara den någon annanstans.
   3. Klicka på den stora knappen **Skapa videon**.
      Under stapeln står ungefär när videon blir klar, till exempel **Klar ungefär kl. 15:42**.
      Tiden räknas om hela tiden efter hur fort det går. Tittar du på film eller spelar på
      datorn under tiden kan det ta längre tid, eftersom grafikkortet då har annat att göra.
      Datorn hålls vaken tills videon är klar, men skärmen får släckas. Fäll inte ner locket
      på en bärbar dator, för då somnar den ändå. Har datorn sovit en stund fortsätter videon
      där den var när datorn vaknar, och programmet skriver hur länge den sov.
   4. När videon är klar, klicka på **Titta på videon** eller **Öppna mappen**.
      Under knapparna finns **Kapitel till YouTube**, se **Kapitel till YouTube** nedan.
   Med pulsfil visas hela loppets pulskurva i det svarta fältet under headcam-bilden. Den stora
   siffran till vänster är pulsen just då, och det röda hjärtat på kurvan slår i samma takt
   som ditt hjärta.
   Har klockan sparat dina pulszoner (Garmin gör det) visar skylten bredvid siffran vilken
   zon du är i just nu, till exempel **ZON 4 Tröskel**. Kurvan och siffran får zonens färg:
   grå för zon 1, blå för zon 2, grön för zon 3, orange för zon 4 och röd för zon 5. Zonerna är
   samma som i Garmin Connect. Finns bara din maxpuls i filen räknas zonerna ut från den
   (50, 60, 70, 80 och 90 procent av maxpulsen). Finns ingen av dem visas pulsen utan zoner.
   Med placering visas en linje från start till mål med kontrollerna. Du och de du valde är
   prickar på linjen, där ni var vid samma lopptid. Siffran vid namnet är placeringen vid
   senaste kontrollen. En grön springande figur vinner minst 3 placeringar på sträckan, en
   orange trött figur tappar minst 3. Längst ner till vänster förklaras figurerna (snabb och
   trött). Alla tider på linjen kommer från sträcktiderna i Livelox. Markera målgången i
   steg 3, så står du i mål på linjen precis när du går i mål i filmen.
8. Ladda upp videon på YouTube. Programmet skriver **Karta: Livelox** längst ner i kartkolumnen
   (**Karta och sträcktider: Livelox** när placeringen visas).
   Skriv också i beskrivningen var kartan kommer från, till exempel:
   *Karta och GPS-spår: Livelox (livelox.com). Tävling: [namn], arrangör: [klubb].*
9. Om din YouTube-kanal tjänar pengar, fråga Livelox först. Ange gärna också tävlingen och
   arrangören, som äger kartan.

### Kapitel till YouTube

När videon är klar (Full HD eller 4K) gör programmet en text med ett kapitel för varje
kontroll. Klistrar du in den i beskrivningen på YouTube kan tittarna hoppa direkt till en
kontroll. Varje kapitel börjar 5 sekunder innan du når kontrollen. Tiderna kommer från dina
sträcktider från Livelox, så du måste ha klistrat in dem och valt dig själv.

1. Har du inte klistrat in sträcktiderna, klicka på **Klistra in sträcktider…** i rutan
   **Kapitel till YouTube**. Klistra in tabellen från Livelox (se **Visa placeringen under
   loppet**), välj ditt namn under **Vem är du?** och klicka på **Klar**. Videon ändras inte.
2. Klicka på **Kopiera kapitlen**.
3. Ladda upp videon på YouTube och klistra in texten i **Beskrivning** (Ctrl + V).
4. Spara videon på YouTube. Kapitlen syns som delar i tidslinjen under videon.

Texten sparas också i en fil bredvid videon, med **_kapitel** på slutet (till exempel
`OL-video_kapitel.txt`). YouTube vill att första kapitlet börjar på 0:00, att det finns minst
tre kapitel och att varje kapitel är minst 10 sekunder långt. Ligger två kontroller närmare än
10 sekunder blir de ett kapitel, till exempel **Kontroll 3 och 4**. Saknar du en stämpling
hoppas den kontrollen över.

### Bara vissa delar av loppet (Full HD och 4K)

Som standard tas hela loppet med. Vill du bara ha vissa delar, till exempel utan promenaden
till starten, kan du välja dem själv. Valet ligger gömt så att det inte stör: det finns under
**Avancerade val** i steg 5 när du har valt Full HD eller 4K.

1. Klicka på **Avancerade val** i steg 5 och sedan på **Välj delar…**. En stor ruta öppnas.
2. Spela filmen med ▶ (eller dra reglaget) till där en del ska börja och klicka på
   **Börja här**.
3. Spela eller dra till där delen ska sluta och klicka på **Sluta här**. Delen syns som ett
   lila fält på tidslinjen och i listan **Dina delar**. Upprepa 2 och 3 för fler delar.
4. Vill du ta bort en del klickar du på ✕ vid den. **Titta** spelar upp delen.
5. Klicka på **Klar** och sedan på **Skapa videon**.

Delarna sätts ihop till en enda video. Lång tid mellan delarna blir inget uppehåll, videon
hoppar bara vidare. Livelox, puls, placering och klocka följer med och visar rätt tid på
varje del. Under **Avancerade val** kan du klicka på **Ta med hela loppet igen**.
YouTube-kapitlen görs bara för hela loppet, eftersom tiderna inte stämmer när delar saknas.

### Kort video för mobilen (Reels)

Valet **Reels för mobilen** i steg 5 gör en kort video på högst 1 minut i stående format
(9:16) för TikTok, Instagram och Reels. Headcam-filmen fyller hela bilden; eftersom filmen är
liggande syns mittendelen av den. Livelox-kartan ligger uppe till höger som ett genomskinligt
lager: det vita i kartan tas bort, resten av kartan är lite genomskinlig och kanterna tonas
ut, så att filmen syns igenom. Är filmen mörk, till exempel vid natt-OL, läggs en ljusare
slöja bakom kartan, så att det vita fortfarande ser vitt ut. Hela
Livelox-inspelningen syns, inget skärs bort. Har du kryssat i puls, placering, höjd och fart
eller klocka under **I videon** i steg 1 ligger de nertill i den korta videon, direkt ovanpå
filmen utan svart bakgrund. Har du valt flera staplas de ovanpå varandra, den första närmast
nederkanten. Vill du ha både
en YouTube-video och en kort video gör du dem efter varandra: skapa den ena, välj den andra
och klicka på **Skapa videon** igen.

1. Välj **Reels för mobilen** i steg 5.
2. Programmet har redan föreslagit några bitar: starten, några ställen i loppet och
   målgången. De syns som lila streck under **Bitar i den korta videon**. Har du klistrat in
   sträcktider och valt dig själv (se **Visa placeringen under loppet**) är bitarna de
   kontroller där du tappade mest och där du var snabbast.
   Är du nöjd med förslaget kan du gå direkt till punkt 7.
3. Vill du ändra bitarna, klicka på **Ändra bitar…**. En stor ruta öppnas.
   Spela filmen med ▶ eller dra reglaget till något du vill ha med och klicka på
   **Ta med den här biten**. Telefonbilden och tidslinjen följer med medan filmen spelas. Biten blir
   8 sekunder lång och börjar 3 sekunder före det du pekade på.
4. Klicka på **▶ Titta** för att se en bit, eller **✕** för att ta bort den. Den lilla
   telefonen till höger visar hur videon blir. Ångrar du dig, klicka på **Börja om med
   förslaget**.
5. Överst i listan står hur lång videon blir, högst 60 sekunder. Är den full, ta bort en bit
   innan du lägger till en ny.
6. Klicka på **Klar** när du är nöjd med bitarna.
7. Kontrollera var videon sparas. Den sparas bredvid den vanliga videon och heter som den,
   med **_kort** på slutet (till exempel `OL-video_kort.mp4`). Klicka på **Ändra…** om du vill
   spara den någon annanstans.
8. Klicka på **Skapa videon**. Det tar oftast en eller några minuter.
9. Klicka på **Titta på videon** eller **Öppna mappen**. Skicka filen till mobilen och ladda
   upp den. Skriv även här i beskrivningen var kartan kommer från.

### Visa placeringen under loppet

1. Kryssa i **Placering** under **I videon** i steg 1 och klicka på **Nästa**.
2. Öppna loppet i Livelox och välj din klass. Programmet visar samma steg i högra rutan
   tills du har klistrat in.
3. Klicka på **Table** överst till höger. Då visas sträcktiderna som en tabell.

    ![Menyn överst i Livelox med Table och kopieringsknappen](livelox_tabell.png)

    *Skärmbild: Livelox.*

4. Klicka på kopieringsknappen på rad 2, bredvid **Times** (se bilden ovan). Hela tabellen
   kopieras. Du behöver inte markera något.
5. **1 Klistra in sträcktiderna:** Klicka i rutan i programmet och klistra in med **Ctrl + V**.
   Programmet skriver hur många löpare och kontroller det hittade.
6. **2 Vem är du?** Välj ditt namn i listan. Programmet minns namnet till nästa gång (klicka på
   **Glöm mitt namn** för att ta bort det). Är du inte med, eller vill du ha mer plats för
   linjen? Välj **Ingen, visa bara linjen**. Då visas ingen stor placeringssiffra.
7. **3 Välj vilka som syns:** Kryssa i upp till 8 löpare (du räknas med). Snabbknapparna
   **Topp 5 + du**, **Närmast dig** och **Din klubb** fyller i listan åt dig. Kolumnen längst
   till höger visar hur namnet skrivs i videon, till exempel **Anna B.**
8. Kryssa i **De jag visar med namn vet om det och tycker att det är okej** bara om du har
   frågat dem. Annars visas de andra bara med placering, utan namn.
9. Klicka på **Nästa** och fortsätt med steg 2.

Felstämplade löpare skrivs aldrig ut som felstämplade i videon. Pricken tonas bara bort vid
kontrollen som saknas. Löpare som inte startade går inte att välja. Sträcktiderna sparas bara
i programmet på din dator och skickas aldrig någonstans.

Andra löpares namn och placeringar är personuppgifter. Fråga dem du visar med namn innan du
lägger ut videon, och var extra försiktig med barn och ungdomar (se villkoren, punkt 3).

### Hämta filen från Garmin

1. Gå till **connect.garmin.com** i webbläsaren och logga in.
2. Öppna aktiviteten för ditt lopp.
3. Klicka på **kugghjulet** uppe till höger och välj **Export File**.
4. Du får en zip-fil. Välj den direkt i programmet (eller packa upp .fit-filen först).

Utan internet: anslut klockan till datorn med USB-kabeln. Filerna ligger i mappen
**GARMIN\Activity** på klockan. Den senaste filen är ditt senaste pass.

Filen från klockan läses bara på din dator. Den skickas aldrig någonstans. Men tänk på att
pulsen syns för alla som tittar på videon när du lägger upp den på YouTube. Vill du inte det,
välj inte **Puls**.

> Stänger du programmet medan en video skapas, frågar det om du vill avbryta. Den halvfärdiga
> filen tas då bort.
