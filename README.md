# AI Civilization

A local prototype of an autonomous-villager civilization simulator, split between
a deterministic Luanti mod and a Python cognitive service. The working slice
includes persistent Q-learning, SQLite memories and trust, strict action schemas,
TF-IDF memory retrieval, skill progression and one-time mentor-prior transfer,
gossip propagation, voteable emergent laws, append-only telemetry, serialized
Ollama requests, a no-LLM background LOD, and a Luanti mod with pathfinding
harvest behavior, basic shelter construction, theft/trade/crafting, spectator
inspection, and god-mode events.

This is a prototype, not a finished AAA game. It uses simple placeholder villager
assets and a compact 2x2 shelter; there is no polished animation/asset pipeline,
vector embedding model, or production-scale simulation profiler. Ollama is
optional for API and learning tests; when unavailable, the backend logs the
failure and uses its learned Q-table fallback.

## Requirements

- Windows 11
- Python 3.11+
- Luanti with VoxeLibre (optional for backend-only testing)
- Ollama and the two model tags (optional; active-camera decisions use the RL
  fallback when Ollama is unavailable)

## Start the cognitive backend

From this directory in PowerShell:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn cognitive_backend.main:app --host 127.0.0.1 --port 8000
```

Open [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs) to exercise the
API, or open [http://127.0.0.1:8000/demo](http://127.0.0.1:8000/demo) for the
interactive browser test console. `POST /agent/decide` accepts the world-state
schema and returns a constrained villager action. `POST /agent/event` records
interactions and updates directed trust; `/agent/gossip` shares each villager's
strongest trust beliefs once per day; `/agent/mentor` transfers mastered skills
and Q priors; and the `/town/charter` routes propose and vote on laws. SQLite is
initialized at `data/civilization.db`; set `CIVILIZATION_DB` to use a different
location. Chronicle events and learning curves are appended under `telemetry/`.
Nightly reflection is available at `POST /reflection/nightly`; it requires both
Ollama model tags, compresses recent experiences into villager beliefs, and can
cast charter votes using each villager's ID.

## Publish the browser console and API

The GitHub Pages workflow publishes the interactive console at
https://shivbatra999.github.io/AI-VILLAGE/. In repository settings, set
**Settings > Pages > Build and deployment > Source** to **GitHub Actions**.
The workflow deploys on pushes to `master`.

GitHub Pages cannot run the Python API. The Render Blueprint in `render.yaml`
deploys the API on Render's free web-service plan. It uses Neon Postgres so
learned values survive Render's sleep/restart cycles:

1. Create a free Postgres project on [Neon](https://neon.tech/) and copy its
   pooled connection string.
2. In GitHub, add that string as the repository Actions secret named
   `DATABASE_URL` under **Settings > Secrets and variables > Actions**. The
   hourly training workflow connects to Neon directly and runs one practice
   episode for each villager. Scheduled runs skip safely until this secret is
   configured.
3. Open the [Render Blueprint deploy page](https://render.com/deploy?repo=https://github.com/shivbatra999/AI-VILLAGE),
   choose the **Free** plan, and provide the same `DATABASE_URL` when prompted.
   Render's free service sleeps after 15 idle minutes; it wakes on a request.
4. Once Pages is enabled and both services finish deploying, enter the
   Render `https://<service-name>.onrender.com` URL in the console's
   **Backend base URL** field and select **Connect**.

Neon's free plan currently includes 1 GB storage and 100 compute-hours per
project per month; Render's free web service sleeps when idle and has an
ephemeral filesystem, so Postgres—not local files—holds the learning state.
The scheduled workflow runs hourly, not continuously, and GitHub may delay
scheduled jobs. Training means synthetic Q-learning practice with a fixed
reward function; it does not retrain the language model. Real in-game learning
still requires Luanti events. Ollama/LLM reflection is not hosted by this setup.

Example decision request:

```json
{
  "agent_id": "villager_01",
  "name": "Maren",
  "sim_time": "Day 1, 12:00",
  "lod_tier": "ACTIVE_CAMERA",
  "needs": {"hunger": 82, "energy": 70, "health": 100},
  "perception": {
    "nearby_nodes": ["farming:wheat_8"],
    "town_stockpile": {"food": 8, "wood": 34, "stone": 12},
    "active_laws": []
  }
}
```

## Optional Ollama setup

Pull the base models, then create the local tags:

```powershell
ollama pull huihui_ai/qwen2.5-abliterate:3b
ollama pull huihui_ai/qwen2.5-abliterate:7b
ollama create village-day-3b -f ollama-models/Modelfile.daytime_3b
ollama create village-night-7b -f ollama-models/Modelfile.night_7b
```

Override `OLLAMA_URL`, `OLLAMA_DAY_MODEL`, and `OLLAMA_NIGHT_MODEL` as needed.
Only one model request is admitted at a time; requests use a 2048-token context.

## Install and test the Luanti mod

Copy `luanti-mod` into the Luanti `mods` folder as a directory named
`ai_civilization`, then enable it in the world. Add this to `minetest.conf` to
permit only this mod to make HTTP requests:

```ini
secure.http_mods = ai_civilization
ai_civilization_api_url = http://127.0.0.1:8000
```

Start the backend first. In-game, `/ai_spawn Maren` creates a villager;
right-click it to inspect thoughts, learned action values, skills, memories, and
nearby trust; `/ai_inspect` opens the event chronicle; `/ai_controls` opens
drought, wolf-raid, resource-drop, and time-speed controls. The `STEAL` action
has a hidden-success reward and a caught-stealing trust/norm penalty. For
backend-only testing, use the interactive API docs without installing Luanti.
The browser console writes its test events to the same persistent SQLite
database as the Luanti mod.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest
```
