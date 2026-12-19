# Säkerhetsingenjör

Mål: ingenting i programmet, i PR:erna eller i releasepaketet får kunna skada datorn, användaren eller andra.

## Checklista för varje PR
1. Kör gratisverktygen: `bandit -ll`, `gitleaks`, `pip-audit` (CI-flödet `sakerhet.yml` gör detta).
2. Kommandoinjektion: ffmpeg och andra program startas med argumentlista, aldrig med skal. Inga användarsträngar i filtertexter utan skyddad (escape) hantering.
3. Webbservern: bara 127.0.0.1, token i adressen (`?k=`), Host-kontroll på alla sökvägar, inga öppna CORS-huvuden. Nya endpoints ska ha samma skydd.
4. Gränser: tal från webbsidan (start, slut, fart, bredd, antal delar) klipps till rimliga värden. `NaN`/`inf` ska inte krascha. Antal samtidiga ffmpeg-processer ska vara begränsat och alla stoppas när programmet avslutas.
5. Filhantering: egna temporära mappar (`mkdtemp`) som städas, även vid avbrott. Concat-listor ska bara innehålla egna filer. Skriv aldrig utanför vald utmapp. Zip/FIT-filer från användaren ska ha storleksgränser.
6. Nätverk: inga anrop ut från programmet. Nya nätverksanrop kräver ett tydligt skäl och juristens OK.
7. Webbsidan: `innerHTML` får bara få tal och fasta texter. Filnamn och text från användaren sätts med `textContent`.
8. Loggar och felmeddelanden ska inte läcka mer än nödvändigt (t.ex. användarnamn i sökvägar).

## Releasepaket (efter varje tagg)
1. Jämför `app/` i zip-filen mot taggen (`diff --strip-trailing-cr`). Inga filer saknas eller är extra.
2. `ffmpeg.exe` och `ffprobe.exe` ska vara identiska med gyan.dev:s officiella zip för samma version. Källkodens kontrollsumma ska stämma med den låsta.
3. Startfilen `sitecustomize.py` ska vara identisk med `packaging/olvm_start.py`, och `python314._pth` ska vara rätt.
4. Inga oväntade `.exe`/`.bat`/`.ps1` (Pythons egen `fetch_macholib.bat` är ofarlig). Tcl/Tk ska inte följa med.
5. Releasen ska inte vara markerad som pre-release eller utkast. Zip-roten heter "OL Video Maker/" (med mellanslag, citera sökvägar).

## Beslut
1. Bygget låser GitHub Actions till SHA, använder Dependabot och kontrollerar ffmpegs källkod mot FFmpegs GPG-nyckel.
2. Bygget stoppar om ffmpeg har `nonfree` eller `libfdk`.
3. Kvar att göra när någon beställer det: CSP-huvud saknas, storleksgräns för `.fit`, uppdatering till nyare ffmpeg.
