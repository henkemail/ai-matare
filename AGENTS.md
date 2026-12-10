# AGENTS.md – regler för Grok Build (AI meter)

Grok Build läser den här filen automatiskt vid start. Läs den först, varje session.

## Gemensamma regler

- Jobba bara i den här mappen. Rör aldrig `~/LokalAI`, `~/.codex` eller `~/.grok/auth.json`.
- Ingen skarp kund- eller persondata i repo, tester eller labb; bara testdata. Inga lösenord, nycklar eller tokens i git eller i utskrifter.
- En gren per ändring. Committa på grenen. Merge till main och push får göras när Henrik uttryckligen sagt ja i sessionen, aldrig på eget initiativ. Aldrig force-push eller omskriven historik.
- Backup före varje deploy eller installation. Produktionsdeploy bara efter Henriks ja.
- Kör hela testsviten före commit: `python3 -m unittest discover -s tests`
- Generiska lösningar, inga specialfall per sajt eller app.
- Inga extra kostnader (betaltjänster, nya prenumerationer) utan Henriks ja.
- När du är klar: skriv en kort sammanfattning (gren, commit, tester, vad som återstår) som Henrik kan klistra in till Grok Bot (Utvecklaren) för granskning och deploy. TidBot-tidbokning gör Grok Bot.

## Det här repot: AI meter

- **Installation:** lokalt på Henriks Mac via launchd-jobbet `se.idealis.ai-matare` (`bash scripts/install.sh`). Rör inte det installerade launchd-jobbet. Installation bara efter Henriks ja.
- **Backup före installation:** kopiera klonen till en backupmapp utanför repot, t.ex. `tar czf <backupmapp>/ai-matare-src-$(date +%Y%m%d-%H%M%S).tar.gz -C <föräldramapp> ai-matare`.
- **Data:** datamappen (`AI_METER_HOME` / `~/Library/Application Support/ai-matare`) och `~/Library/Logs/ai-matare` är riktiga data. Ändra aldrig en redan installerad dashboard eller visningssida utanför repot, inklusive mimer-dashboarden.
- **Säkerhet:** läs aldrig `~/.codex/auth.json` eller `~/.grok/auth.json`. Anropa aldrig `wham/usage`. Codex-loggar är privata: ta bara ut siffror, skriv aldrig ut innehållet. Öppna sqlite bara läs-endast (`mode=ro`).
- **Testdata:** bara demoläge och fixtures i `tests/`. Committa aldrig `data/`, loggar, databaser eller genererade HTML-rapporter.
- **Tester:** `python3 -m unittest discover -s tests`.
