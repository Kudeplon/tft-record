# tft-record

A personal, **post-game** coaching tool for Teamfight Tactics (Windows desktop app, Python + pywebview).
Documentation in French: [LISEZMOI.md](LISEZMOI.md).

## What it does
- Takes screenshots of my own games while I play, and analyses them **only after the game has ended**:
  gold and interest, level timings, rolldowns, HP losses, item components left on the bench, active traits, shop.
- Retrieves my finished match from the Riot API (TFT-MATCH-V1, ACCOUNT-V1) to compare my final board with
  the comps that perform best, and turns the result into simple, educational advice.
- Builds comp statistics (average placement, top 4, usual units and items) from recent ranked games of
  high-ranked players (TFT-LEAGUE-V1, TFT-MATCH-V1).

## Riot policies
- **Nothing is displayed or computed in game.** No overlay, no live advice: the analysis starts once the game is over.
- No automation of game actions, no reading of game memory, no injection: only screenshots of my own screen.
- Personal use only. The API key is typed by the user in the app's settings and stored locally;
  it is never committed (see `.gitignore`) or shared.
- API calls respect the rate limits of the key (20 requests / s, 100 requests / 2 min) and results are cached locally.
- Champion names and icons come from Riot's Data Dragon.

tft-record isn't endorsed by Riot Games and doesn't reflect the views or opinions of Riot Games or anyone officially
involved in producing or managing Riot Games properties. Riot Games, and all associated properties are trademarks or
registered trademarks of Riot Games, Inc.
