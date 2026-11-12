# Slutrapport

Datum: 2026-11-12. Utgångspunkt: kDolphin/grok-usage commit
`4230e46cce7e56197da61c193c96fc7224cdf435`.

## Nytt

- Codex är inkopplad i `samla` och i rapporten. Källorna är 5 h och vecka. Utan logg står det "Codex: ingen data än". `codex-manuell` är reserv.
- Rapporten följer ljust och mörkt läge via `prefers-color-scheme` och CSS-variabler.
- Favicon är en inbäddad SVG-mätare (data-URI), utan extern fil.
- Veckoprognosen är snittakt från 0 % sju dygn före återställning. 48-timmarslutningen nämns om den skiljer sig mer än 20 %. Överst finns ett stapeldiagram med nuvarande procent och prognos vid reset.

## Vad som fungerar

- `python3 matare.py samla` läser samma SuperGrok-inloggning som grok-usage
  (`~/.grok/auth.json`, fältet `key`) och förnyar mot `https://auth.x.ai/oauth2/token`
  när token är utgången eller får 401. Den uppdaterade token skrivs tillbaka
  till `auth.json`.
- SuperGrok-siffran hämtas med
  `GET https://cli-chat-proxy.grok.com/v1/billing?format=credits`
  och samma klienthuvuden som grok-usage (`xai-grok-cli/0.2.111`).
  Plantyp är valfri berikning via `/v1/user?include=subscription`.
- Om svaret innehåller `productUsage` sparas en rad per produkt (Build, Chatt, …).
- Grok Bot läses som i grok-usage: först nyckelringen
  `com.kdolphin.grok-usage.bot`, annars
  `~/Library/Application Support/Grok Bot/sand-secrets.json`
  dekrypterad med samma Electron-v10-metod (PBKDF2-SHA1, AES-128-CBC via openssl).
  Procenten kommer från
  `POST https://api2.cursor.sh/aiserver.v1.DashboardService/GetSandUsageStatus`.
- Varje lyckad eller misslyckad mätning blir en rad i lokal SQLite:
  tid, källa, procent använt, tid till återställning.
- Codex läses från `~/.codex/sessions` vid `samla`. Bara `rate_limits` i
  `token_count`-rader används. Sparat blir använt procent, återställningstid
  och loggens tidsstämpel, för `codex:5h` och `codex:vecka`. Rapporten visar
  dataålder. `~/.codex/auth.json` läses inte, `wham/usage` anropas inte,
  hela loggen läses inte in i minnet och meddelandetext skrivs inte ut.
  `python3 matare.py codex-manuell <procent> [vecka|5h]` sparar en siffra
  för hand när loggen saknas.
- `rapport.html` är en fristående fil utan nätverksanrop. Den visar
  graf för senaste 48 timmarna, graf per dag, och tabeller för
  förbrukning per dag, vecka och månad. Utan Codex-data står det
  "Codex: ingen data än".
- Sidan följer `prefers-color-scheme` med CSS-variabler. Text, kort,
  diagram och markeringar är läsbara i både ljust och mörkt läge.
- Favicon är en SVG-mätare inbäddad som data-URI. Den har egen bakgrund
  så att den syns i bokmärkesfältet.
- Veckoprognos räknas offline för varje kvot vars period är en vecka
  (inte Codex 5 h). Perioden börjar vid resetdatumet minus sju dygn, med
  0 % använt. Huvudprognosen är snittakten: senaste procent delat med tiden
  sedan periodstart, dragen till reset. Minsta kvadrat på de senaste 48
  timmarna nämns bara om den skiljer sig mer än 20 %. En minsta-kvadrat-linje
  genom alla punkter används inte, eftersom en tät platå drar ner lutningen.
  Utan resetdatum står det "för lite data".
- Överst i `rapport.html` finns ett inline-SVG-stapeldiagram, en stapel per
  kvot. Fylld del är läget nu. En svag, streckad del visar prognosen vid
  reset när den finns, grön på eller under 100 % och röd över. En vågrät
  linje markerar 100 %. Över 130 % kapas med pil och etikett. Färgerna är
  CSS-variabler, så ljust och mörkt läge följer med.
- launchd-mall och skript: `scripts/installera.sh`, `starta.sh`, `stoppa.sh`,
  `avinstallera.sh`.
- Enhetstesterna körs utan nätverk och är gröna. De täcker dekryptering,
  parsning, Codex-logg och insamling, kontrast i båda temana, favicon,
  veckoprognosens matematik, stapeldiagrammet och att exempelrapporten har minst två mätpunkter.
- `python3 matare.py demo` skriver exempeldata bara i `.demo/` (gitignorerat)
  så att grafen kan granskas utan riktig inloggning.

## Vad som inte är gjort

- Launchd-jobbet är **inte installerat**. Det här byggdes inte på din Mac,
  och prompten bad om att kommandona visas innan jobbet läggs in.
  Därför finns inga riktiga mätpunkter från launchd. Exempelrapporten är
  syntetisk: en kurva över 48 timmar och två punkter med 15 minuters
  mellanrum, plus veckoprognos på den datan.
- Grok Bot visas totalt. Varken grok-usage eller `GetSandUsageStatus` ger
  en uppdelning per bot.
- Tre valfria Bot-anrop i grok-usage (åtkomst, hård gräns, usage-summary)
  hoppas över. De ändrar inte procenten, bara på-köpet-saldo och spärrorsak.

## Så här loggar du två riktiga punkter

Kör inte det här åt mig i en annan miljö. På din Mac:

```bash
git clone https://github.com/henkemail/ai-matare.git
cd ai-matare
bash scripts/installera.sh
python3 matare.py samla
# vänta 15 minuter, eller kör samla en gång till om du vill ha två punkter direkt
python3 matare.py senaste
open "$HOME/Library/Application Support/ai-matare/rapport.html"
```

Stoppa senare med `bash scripts/stoppa.sh`. Avinstallera med
`bash scripts/avinstallera.sh`.

## Risker

- Båda kvot-API:erna är inofficiella. xAI eller Cursor kan ändra dem utan
  förvarning, och då slutar nya rader att få siffror. Felet sparas som en rad
  med `ok = 0`, utan token.
- Förnyelse skriver om `~/.grok/auth.json`, samma fil som `grok`-CLI använder.
  Skrivningen är atomisk, men ett avbrott mitt i är ändå en risk. Ta en kopia
  av filen om du är osäker.
- När Bot-token förnyas anropas `security` med lösenordet som argument.
  Det kan synas en kort stund i processlistan. Token skrivs inte till logg
  eller repo. Loggar maskeras med `redact` om ett fel råkar innehålla en JWT.
- launchd i viloläge hoppar över körningar. En fläktlös Mac som sover får hål
  i kurvan. Det är förväntat.
- Nyckelringen kan vägra launchd första gången. Öppna då Grok Usage eller
  Grok Bot en gång i den grafiska sessionen och kör `python3 matare.py samla`
  i Terminal så att macOS får fråga.
- Inga hemligheter ska committas. `.gitignore` utesluter SQLite, loggar,
  `.env`, `.demo/` och `rapport.html`. Kontrollera `git status` innan push
  om du kör mätaren inuti repot.
