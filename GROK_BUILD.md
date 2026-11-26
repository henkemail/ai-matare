# AI-mätaren – startinstruktion för Grok Build

Läs detta först, varje session.

## Var du får jobba
- Jobba **bara** i `~/kod/ai-matare` (det här git-repot).
- Läs, lista eller rör **aldrig** `~/LokalAI`, Bria-mapparna eller andra privata datamappar.

## Säkerhetsregler (gäller alltid)
- Läs aldrig `~/.codex/auth.json` eller `~/.grok/auth.json`.
- Anropa aldrig `wham/usage`.
- Codex-loggar är privata: extrahera bara siffror, skriv aldrig ut innehåll.
- SQLite bara skrivskyddat (`mode=ro`).
- Ändra inte mimer-dashboarden.
- Rör inte den installerade launchd-tjänsten; installation gör Henrik själv med `scripts/installera.sh`.

## Data och tester
- Använd bara påhittad testdata (demoläge och fixtures i `tests/`). Checka aldrig in `data/`, loggar, databaser eller `rapport.html`.
- Kör `python3 -m pytest tests` (eller `python3 tests/test_matare.py`) innan du säger att du är klar.

## Leverans
- Lämna ändringarna som en commit på en egen gren (t.ex. `grok/<kort-namn>`), aldrig direkt på `main`. Henrik granskar och slår ihop.
- Ingen `git push` – Henrik pushar till GitHub (henkemail/ai-matare) efter granskning.
- Önskelistan finns i projektdokumentet "PROJEKT – AI-mätaren" (Google Docs).
- Bygg generellt: inga specialfall.

## Innan Henrik installerar
- Ta alltid en backup först: `tar czf ~/Developer/backups/ai-matare-src-$(date +%Y%m%d-%H%M%S).tar.gz -C ~/kod ai-matare`.

## Startkommando
```
cd ~/kod/ai-matare && grok --sandbox workspace --deny "Bash(git push*)" "Läs GROK_BUILD.md och följ den. Uppgift: <beskriv uppgiften>"
```
(Utan `--always-approve`, så du godkänner varje steg.)
