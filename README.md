# AI-kvotmätare

Lokal mätare för Mac (lätt, inget som ligger och fläktar). Den loggar hur mycket
av AI-kvoten som är använd, var 15:e minut, och skriver en HTML-sida med grafer
och tabeller. Sidan öppnas som en fil. Ingen webbserver, inget skickas till tredje part.

Utgångspunkt: [kDolphin/grok-usage](https://github.com/kDolphin/grok-usage)
commit `4230e46cce7e56197da61c193c96fc7224cdf435`. Samma inloggningsfiler och
samma kvot-anrop. Se [NOTICE.md](NOTICE.md).

## Vad som mäts

| Källa | Hur |
| --- | --- |
| SuperGrok, totalt | `GET https://cli-chat-proxy.grok.com/v1/billing?format=credits` med token från `~/.grok/auth.json` |
| Build, Chatt och övriga produkter | samma svar, fältet `productUsage`, en rad per produkt om API:t skickar den |
| Grok Bot, totalt | `POST https://api2.cursor.sh/aiserver.v1.DashboardService/GetSandUsageStatus` |
| Codex / ChatGPT | TODO. Ingen stabil officiell väg. Se slutet. |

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
- Olika källor är olika potter. Lägg inte ihop SuperGrok och Grok Bot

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

## Codex / ChatGPT

TODO. Codex-kvoten har inget stabilt, dokumenterat API i grok-usage.
Ett vanligt men inofficiellt anrop (`chatgpt.com/backend-api/wham/usage` med
`~/.codex/auth.json`) kan sluta fungera utan förvarning, så det är inte inkopplat.
