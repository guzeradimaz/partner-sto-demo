# СТО Partner: proposal, demos and a working booking bot

A commercial proposal with live demos, made for the СТО «Partner» car service in Minsk (12/1 Akademika Kuprevicha St, Uruchye): diagnostics, suspension and body repair. The demos are concepts. They were made without the business's involvement.

Live: https://guzerchuk.site/demo/partner-sto/

| Path | What it is |
| --- | --- |
| `public/index.html` | Commercial proposal (КП): pains from their reviews, the offer, embedded demos, price, timeline |
| `public/bot/` | Web emulator of the Telegram bot, client and master sides: booking, reminder, "late 15 min" with queue recalculation, "come earlier" offer, car status and works approval, body repair by photo, review reply helper. "Сценарий" autoplays the main flow |
| `public/site/` | One-page business card site with the embedded booking widget, services, rating, contacts |
| `public/widget/` | Embeddable booking widget (one HTML). Talks to the bot's API at `../api/`, falls back to local mock data. `engine.js` is a JS port of the slot engine |
| `public/insta/` | Instagram Direct automation emulator (generic `index.html`, Partner data in `brand.js`; the handle is a placeholder) |
| `public/data/config.json` | Copy of `bot/config.json`: services, durations, posts, statuses (approximate values) |
| `public/tokens.css` | Shared design tokens (graphite, signal orange accent, Oswald + Golos Text) |
| `public/img/` | Stock photos from Wikimedia Commons; see `img/CREDITS.txt` for licenses |
| `bot/` | The real bot: Python 3.11 + aiogram 3 + FastAPI + SQLite, pytest suite, Docker. See `bot/README.md` (Russian) |
| `SHOWCASE.md` | 2-minute demo script and questions for the owner (Russian) |

The web pages are static HTML/CSS/JS with no build step:

```bash
cd public && python3 -m http.server 8080
```

Deploy the pages with `./deploy.sh`. The bot is not deployed: it needs a token from @BotFather (see `bot/README.md`).

Author: Dmitry Guzerchuk, [guzerchuk.site](https://guzerchuk.site)
