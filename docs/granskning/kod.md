# Kodgranskare

## Checklista för varje PR
1. Kontrollera att PR:en inte har konflikt mot `main` och att CI är grön.
2. Kör testerna: `python -m unittest discover -s tests -v`. Nya funktioner ska ha tester.
3. Programmet använder bara Pythons standardbibliotek och ffmpeg. Nya beroenden kräver juristens OK.
4. ffmpeg startas med argumentlista, aldrig med skal (`shell=True`). Värden från användaren ska begränsas (tal inom gränser, `NaN`/`inf` ska inte krascha; fånga `ValueError` och `OverflowError`).
5. Webbservern ska ligga kvar på 127.0.0.1, bakom token (`?k=`) och Host-kontroll. Nya sökvägar (endpoints) ska gå genom samma kontroll.
6. Temporära filer: egen `mkdtemp`-mapp som alltid tas bort, även vid Avbryt. Utfilen tas bort vid fel.
7. Utdata ska vara H.264 + AAC (YouTube). Inget `libfdk_aac`, inget nonfree.
8. Inga personnamn i kod, kommentarer eller dokument. Skriv "utvecklarna".
9. Testdata ska vara påhittade (se `tools/readme_bilder/LASMIG.md`). Aldrig riktiga resultatlistor, inte ens med utbytta namn.

## Versions-PR (release)
1. Versionsnumret ska vara rätt överallt: `ol_video_maker/__init__.py`, `README.md` (två ställen), `docs/INSTALLERA.md`, `.github/ISSUE_TEMPLATE/1_fel.yml`. Sök efter det gamla numret.
2. `packaging/release_notes.md`: ny rubrik "Nyheter i version X", och föregående blir "Från version Y". Texten ska stämma med de mergade PR:erna.
3. `grep -rni` efter ägarens namn ska ge noll träffar.
4. Påminn: versions-PR:en ska vara MERGAD innan taggen skapas, annars bygger taggen på gammal kod. Pre-release ska inte kryssas i (guiderna länkar till `releases/latest`).

## Lärdomar
- Små anmärkningar som inte blockerar skrivs som kommentar i PR:en. Bara fel som ger fel resultat för användaren stoppar merge.
- Tidsuppskattningen i steg 5 ska räkna med nya moment som tar tid (t.ex. ljusmätning, start per del).
