# AI-kvotmätare

Lokal mätare för Mac (lätt, inget som ligger och fläktar). Den loggar hur mycket
av AI-kvoten som är använd, var 15:e minut, och skriver en HTML-sida med grafer
och tabeller. Sidan öppnas som en fil. Ingen webbserver, inget skickas till tredje part.

Utgångspunkt: [kDolphin/grok-usage](https://github.com/kDolphin/grok-usage)
commit `4230e46cce7e56197da61c193c96fc7224cdf435`. SuperGrok och Grok Bot använder
samma inloggningsfiler och samma kvot-anrop. Codex läses bara lokalt.
Se [NOTICE.md](NOTICE.md).

## Vad som mäts

| Källa | Hur |
| --- | --- |
| SuperGrok, totalt | `GET https://cli-chat-proxy.grok.com/v1/billing?format=credits` med token från `~/.grok/auth.json`. Totalen är fältet `creditUsagePercent`; saknas det används summan av alla delposter |
| Build, Imagine, App Builder, Chatt och övriga produkter | samma svar, fältet `productUsage`, en rad per produkt som API:t skickar. Nya produkter visas utan kodändring; `labels.py` ger bara snyggare namn, annars härleds namnet ur nyckeln |
| Grok Bot, totalt | `POST https://api2.cursor.sh/aiserver.v1.DashboardService/GetSandUsageStatus` |
| Codex, 5 h och vecka | Senaste `token_count` med `rate_limits` i `~/.codex/sessions`. Ingen auth-fil och inget nätanrop. |

Grok Bot delas inte upp per bot. grok-usage och användningsanropet ger en
samlad procent, så tabellen visar totalen.

## Krav

- macOS
- Python 3.10 eller nyare (`python3`)
- `openssl` (finns med macOS, behövs bara om Grok Bot-token ska dekrypteras)
- Inloggning som grok-usage redan använder:
  - SuperGrok: kör `grok` en gång så att `~/.grok/auth.json` finns
  - Grok Bot: antingen inloggning i appen Grok Usage (nyckelring `com.kdolphin.grok-usage.bot`) eller lokal Grok Bot (`~/Library/Application Support/Grok Bot/sand-secrets.json`)

Inga lösenord, token eller cookies ligger i den här koden. De läses bara från
din dator när skriptet körs, och skrivs aldrig till loggen. Om SuperGrok-token
är på väg att gå ut förnyas den mot `auth.x.ai` och `~/.grok/auth.json` skrivs
om, på samma sätt som grok-usage.

Codex använder ingen token. `~/.codex/auth.json` läses inte, och inget anrop
görs mot Codex eller ChatGPT. Loggarna läses bakifrån, en rad i taget, och
bara `rate_limits` ur `token_count` behålls.

## Installera

Klona repot och ställ dig i det. Byt inte ut sökvägarna i mallen för hand.
Installationsskriptet gör det.

```bash
git clone https://github.com/henkemail/ai-matare.git
cd ai-matare
bash scripts/installera.sh
```

Det skriptet:

1. skapar `~/Library/Logs/ai-matare/` och `~/Library/Application Support/ai-matare/`
2. fyller i `launchd/se.idealis.ai-matare.plist.example`
3. sparar resultatet som `~/Library/LaunchAgents/se.idealis.ai-matare.plist`
4. startar jobbet i din användarsession (`gui/$UID`, inte som root)

Jobbet kör `python3 matare.py samla` vid start och sedan var 900:e sekund.
Varje körning är ett kort anrop och avslutas direkt.

Öppna rapporten:

```bash
open "$HOME/Library/Application Support/ai-matare/rapport.html"
```

## Starta

Om jobbet redan är installerat men stoppat:

```bash
bash scripts/starta.sh
```

En mätning utan att vänta på launchd:

```bash
python3 matare.py samla
python3 matare.py senaste
```

Codex utan färsk loggrad, som manuell reserv:

```bash
python3 matare.py codex-manuell 19,5 vecka
python3 matare.py codex-manuell 8
```

`5h` är standard om fönstret utelämnas. Procent ska vara 0 till 100.

## Stoppa

Jobbet stannar. Databasen ligger kvar.

```bash
bash scripts/stoppa.sh
```

## Avinstallera

Tar bort plisten och laddar ur jobbet. Historiken tas inte bort.

```bash
bash scripts/avinstallera.sh
```

Radera historiken själv, om du vill:

```bash
rm -rf "$HOME/Library/Application Support/ai-matare" "$HOME/Library/Logs/ai-matare"
```

## Filer på din Mac

| Fil | Innehåll |
| --- | --- |
| `~/Library/Application Support/ai-matare/matare.sqlite` | mätningarna |
| `~/Library/Application Support/ai-matare/rapport.html` | grafer och tabeller |
| `~/Library/Logs/ai-matare/` | det launchd skriver |

SQLite-filen, loggar, `.env` och genererad HTML med mätdata är gitignorerade
och ska inte committas.

## Rapporten

- Grafer: varje mätning de senaste 48 timmarna, och sista mätningen per dag under två månader
- Tabeller: förbrukning per dag, vecka och månad, en rad per källa
- Förbrukning är hur många procentenheter kvoten steg mellan två mätningar
- Om procenten faller mer än en enhet räknas det som en återställning, inte som negativ förbrukning
- Olika källor är olika potter. Lägg inte ihop SuperGrok, Grok Bot och Codex
- Codex visar dataålder, tiden sedan loggens tidsstämpel. Utan data står det "Codex: ingen data än"
- SuperGrok-kortet listar alla delposter från senaste svaret och deras summa, även de som ligger på 0 %. Delposter som inte kom med i senaste svaret visas inte längre
- Har en kvots fönster återställts efter senaste mätningen (t.ex. Codex 5 h), eller om siffran inte gick att läsa, står det "okänt" i dämpad grå och ingen stapel ritas. En mätt 0 % är något annat: siffran 0,0 % och etiketten ny kvot, utan stapel, i diagrammet och på kortet. Vid utgånget fönster står det "Ingen mätning i aktuellt fönster" och ingen prognos görs
- Sidan följer systemets ljusa eller mörka läge via `prefers-color-scheme` och CSS-variabler. Båda lägena är läsbara
- Ikonen i bokmärkesfältet är en inbäddad SVG-mätare. Ingen extern fil och inget nätanrop
- Överst: en stapel per kvot. Fylld del är läget nu, och en svag streckad del är prognosen vid reset när den finns. Vågrät linje vid 100 %. Prognosdelen är grön på eller under taket, röd över. Över 130 % kapas med pil och etikett. Under procentsiffrorna står tiden kvar till återställning, räknad när rapporten skapas: `1d 4h`, `5h 20m` eller `38m`. Saknas tid, eller är fönstret utgånget, står det –. Raden är grå, och röd om prognosen är över 100 %. En delkvot utan egen tid visar SuperGroks. Varje SuperGrok-delkvot från senaste svaret har en egen stapel, även vid 0 %, i ordningen SuperGrok, delkvoterna, Grok Bot, Codex vecka och Codex 5 h. En mätt 0 % har ingen stapel, bara siffran 0,0 % och etiketten ny kvot. Blir det många etiketter krymps texten, och vid behov breddas diagrammet så att de inte krockar. Inline-SVG, färger via CSS-variablerna
- Veckoprognos för kvoter med veckofönster. Perioden börjar vid återställning minus sju dygn med 0 % använt. Huvudprognosen är snittakten (senaste procent delat med tiden sedan periodstart) dragen till resetdatumet. Lutningen de senaste 48 timmarna nämns om den skiljer sig mer än 20 %. Grön markering på eller under 100 %, röd över, och då tiden då taket nås. Utan resetdatum står det "för lite data". Codex 5 h ingår inte

## Prov utan riktiga kvoter

```bash
python3 matare.py demo
open .demo/rapport.html
```

Det skriver bara i `.demo/` och rör inte den riktiga databasen. Märkt exempeldata.

## Tester

```bash
python3 -m unittest discover -s tests
```

## Tidsgränser

En mätomgång ska aldrig hänga. Nätanrop har 12–20 s tidsgräns, nyckelringen (`security`) och `openssl` 10 s, SQLite väntar högst 15 s på lås och hela `samla` avbryts efter 120 s. Nätanrop och nyckelring körs innan databasen låses, så en långsam källa blockerar inte nästa körning.

## Codex

`python3 matare.py samla` läser senaste kvoten i `~/.codex/sessions` och sparar två källor när loggen har båda: `Codex 5 h` och `Codex vecka`. Siffrorna är `used_percent`, `resets_at` och radens tidsstämpel.

Codex-rutorna märks "Endast Codex CLI, kan underskatta". ChatGPT-kvoten delas med Hermes (GPT-modeller), och den användningen syns inte i Codex-loggarna. Ingen godkänd automatisk källa för hela kontots användning finns: den enda är `wham/usage` med token ur `~/.codex/auth.json`, och båda är förbjudna här.

Det inofficiella anropet `chatgpt.com/backend-api/wham/usage` är medvetet inte inkopplat. Saknas en loggrad går det att mata in procenten för hand med `codex-manuell`. Den reserven har ingen återställningstid, så veckoprognosen visar då "för lite data" tills en logg har gett ett resetdatum.
