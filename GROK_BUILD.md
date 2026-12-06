# AI-mätaren – startinstruktion för Grok Build

Läs detta först, varje session.

## Var du får jobba
- Jobba **bara** i det här git-repot (den utcheckade klonen).
- Läs, lista eller rör **aldrig** privata datamappar utanför det här repot.

## Säkerhetsregler (gäller alltid)
- Läs aldrig `~/.codex/auth.json` eller `~/.grok/auth.json`.
- Anropa aldrig `wham/usage`.
- Codex-loggar är privata: extrahera bara siffror, skriv aldrig ut innehåll.
- SQLite bara skrivskyddat (`mode=ro`).
- Ändra inte en redan installerad dashboard eller visningssida utanför det här repot.
- Rör inte den installerade launchd-tjänsten; installation gör underhållaren själv med `scripts/installera.sh`.

## Data och tester
- Använd bara påhittad testdata (demoläge och fixtures i `tests/`). Checka aldrig in `data/`, loggar, databaser eller `rapport.html`.
- Kör `python3 -m unittest discover -s tests` (eller `python3 tests/test_matare.py`) innan du säger att du är klar.

## Leverans
- Lämna ändringarna som en commit på en egen gren (t.ex. `grok/<kort-namn>`), aldrig direkt på `main`. Underhållaren granskar och slår ihop.
- Ingen `git push` – underhållaren pushar till GitHub (henkemail/ai-matare) efter granskning.
- Önskelistan hålls utanför det här repot.
- Bygg generellt: inga specialfall.

## Innan underhållaren installerar
- Ta alltid en backup först: kopiera klonen till en backupkatalog utanför repot, till exempel `tar czf /sökväg/till/backups/ai-matare-src-$(date +%Y%m%d-%H%M%S).tar.gz -C /sökväg/till/föräldrakatalog ai-matare`.

## Startkommando
```
cd <den utcheckade klonen> && grok --sandbox workspace --deny "Bash(git push*)" "Läs GROK_BUILD.md och följ den. Uppgift: <beskriv uppgiften>"
```
(Utan `--always-approve`, så du godkänner varje steg.)
