# Odds Data Sources

The app supports direct odds providers through environment variables. This keeps
provider credentials out of source code and lets the same `/api/fetch-odds`
endpoint use HKJC, OddsPro, or Tipsme.

## Supported Provider Slots

### OddsPro

```powershell
$env:HK_ODDS_ODDSPRO_URL="https://provider.example/odds?date={date}&course={course}&race={race}"
$env:HK_ODDS_ODDSPRO_TOKEN="your-token-if-required"
```

### Tipsme

```powershell
$env:HK_ODDS_TIPSME_URL="https://provider.example/odds?date={date}&course={course}&race={race}"
$env:HK_ODDS_TIPSME_TOKEN="your-token-if-required"
```

Then start the app in the same PowerShell window:

```powershell
python server.py
```

## Expected JSON Formats

Map format:

```json
{
  "win": { "1": 5.2, "2": 12 },
  "place": { "1": 1.8, "2": 3.1 }
}
```

Row format:

```json
{
  "odds": [
    { "horse_no": 1, "win_odds": 5.2, "place_odds": 1.8 },
    { "horse_no": 2, "win_odds": 12, "place_odds": 3.1 }
  ]
}
```

Equivalent keys such as `horseNo`, `no`, `winOdds`, and `placeOdds` are also
accepted.

## Notes

- HKJC official GraphQL may return `WHITELIST_ERROR`; this means the public app
  endpoint is restricted.
- OddsPro describes itself as an HKJC-authorized odds information supplier, so
  direct use likely requires a subscription or authorized data endpoint.
- Do not commit provider tokens into the repository.

## AI Web Odds Fallback

When direct odds sources are unavailable, the app can ask AI to extract odds
from a small fixed list of candidate pages. This is intended as a fallback, not
a high-frequency scraper.

```powershell
$env:OPENAI_API_KEY="your-openai-api-key"
$env:OPENAI_BASE_URL="https://aifxo.com/v1"
$env:OPENAI_ODDS_MODEL="gpt-5.2"
$env:OPENAI_ODDS_API_MODE="auto"
$env:HK_AI_ODDS_CACHE_MINUTES="5"
python server.py
```

If you use the default OpenAI endpoint, omit `OPENAI_BASE_URL`. If you use a
compatible relay, set `OPENAI_BASE_URL` to the relay base URL, for example
`https://aifxo.com/v1`.

`OPENAI_ODDS_API_MODE` can be:

- `auto`: try `/responses` first, then fall back to `/chat/completions`
- `responses`: use `/responses` only
- `chat`: use `/chat/completions` only

If `HK_AI_ODDS_URLS` is not set, the app uses default public HKJC candidate
pages in both English and Chinese:

```text
https://bet.hkjc.com/racing/pages/odds_wp.aspx?dv=local&lang=en
https://bet.hkjc.com/racing/pages/odds_wp.aspx?dv=local&lang=ch
```

You can still override it with your own candidate pages. Use either commas or
one URL per line:

```powershell
$env:HK_AI_ODDS_URLS="https://example.com/odds?date={date}&course={course}&race={race},https://example2.com/search?q={date}+{course}+R{race}+odds"
```

Supported URL placeholders:

- `{date}`: `2026-06-03`
- `{date_compact}`: `20260603`
- `{date_dmy}`: `03-06-2026`
- `{course}`: `HV` or `ST`
- `{race}`: race number

Behavior:

- If `OPENAI_API_KEY` is missing, no AI call is made and no token cost is
  incurred.
- Same-race results are cached for `HK_AI_ODDS_CACHE_MINUTES`.
- AI is instructed to return only odds explicitly present in the page text.
- The app still validates horse numbers and numeric odds before applying them.
