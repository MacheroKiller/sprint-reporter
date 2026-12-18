# sprint-reporter

A small CLI tool that connects to a [Taiga](https://taiga.io/) project management instance, pulls the User Stories assigned to you within a range of sprints of a given year (e.g. sprint 1 to sprint 5 of 2026), and uses an LLM to generate a plain-language progress report. The LLM can be a local model via [Ollama](https://ollama.com/) (default: private, no API costs) or Google's [Gemini API](https://ai.google.dev/) (free tier, no local GPU needed).

> **Status: hobby project, work in progress.** This was built to solve a personal, recurring need (writing sprint reports by hand from a Taiga instance with inconsistent data). It is **not** intended for production use in its current form — no test suite yet, minimal error handling, and the architecture is still evolving. See [Roadmap](#roadmap) below.

## Why this exists

Manually reading through dozens of Taiga user stories — often full of Markdown, screenshots, and long Gherkin acceptance-criteria blocks — to write a short progress summary is tedious. This tool automates that: it fetches your assigned stories for a range of sprints, strips out the noise (acceptance criteria, QA scenarios), and asks an LLM to synthesize each one into a single formal paragraph suitable for a report.

With the default Ollama provider everything runs locally except the Taiga API calls, so there's no per-request cost and no story content leaves your machine. With the Gemini provider, story content is sent to Google (see [Choosing an AI provider](#choosing-an-ai-provider)).

## How it works

```
┌─────────────┐      ┌────────────────┐      ┌───────────────┐
│ Taiga API   │ ───▶ │ TaigaClient    │ ───▶ │ IaConnection  │ ───▶ report text
│ (REST)      │      │ (auth, fetch,  │      │ (clean + LLM  │
│             │      │ filter stories)│      │  Ollama/Gemini│
└─────────────┘      └────────────────┘      └───────────────┘
```

1. **Authenticate** against the Taiga API with your username/password (entered interactively; nothing is persisted to disk).
2. **Resolve** your projects, locate every milestone (open or closed) whose slug falls in the requested sprint range of the chosen year (handles zero-padding differences like `sprint-6-2026` vs `sprint-06-2026`), and fetch the User Stories assigned to you, sorted by sprint.
3. **Clean** each story's description — acceptance criteria and Gherkin scenarios are trimmed out before it reaches the LLM, since they add noise without adding value to an executive summary.
4. **Summarize** each story individually through the configured model (`qwen3:8b` on Ollama by default), and build the final report with one `Sprint <n>` section per sprint.

Summarizing story by story (instead of sending the whole sprint in one prompt) keeps each prompt small, which makes small models far more consistent and avoids running out of context.

## Features

- **Sprint ranges**: report from sprint *N* to sprint *M* of one year in a single run (enter the same number twice for a single sprint). Closed sprints are included.
- **Interactive CLI**: validated prompts for the sprint range and year, and hidden password input.
- **Multi-project search**: the sprints are looked up across every Taiga project you are a member of.
- **Tolerant sprint matching**: `sprint-6-2026`, `sprint-06-2026` and `sprint-0006-2026` are treated as the same sprint.
- **Assignee filtering**: only stories where you appear in `assigned_users` are included.
- **Noise removal**: acceptance criteria / Gherkin sections are stripped, and very long descriptions are truncated at the last full sentence (2,500 characters by default).
- **Report grouped by sprint**: paragraphs are grouped under a `Sprint <n>` heading.
- **Two AI providers**: Ollama (local and private) or Gemini (free tier), chosen with `IA_PROVIDER`; any model can be used via `IA_MODEL`.
- **Rate-limit aware**: HTTP 429 responses (common on Gemini's free tier) are retried automatically, honouring `Retry-After`.
- **Clear failures**: missing configuration, Taiga errors and an unreachable AI service are reported with a readable message instead of a traceback; all HTTP calls have timeouts.

## Prerequisites

- Python 3.10+
- One AI provider:
  - [Ollama](https://ollama.com/) installed and running locally, with a model pulled (e.g. `ollama pull qwen3:8b`), **or**
  - a Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey)
- Access credentials to a Taiga instance

## Installation

```bash
git clone https://github.com/MacheroKiller/sprint-reporter.git
cd sprint-reporter
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

## Configuration

Copy the example file and fill it in:

```bash
cp .env.example .env
```

| Variable         | Required        | Description                                                                 |
|------------------|-----------------|-----------------------------------------------------------------------------|
| `TAIGA_URL`      | yes             | Taiga REST API base URL, e.g. `https://taiga.example.com/api/v1/`           |
| `IA_PROVIDER`    | no              | `ollama` (default) or `gemini`                                              |
| `IA_URL`         | with Ollama     | Ollama chat endpoint, usually `http://localhost:11434/api/chat`             |
| `GEMINI_API_KEY` | with Gemini     | API key from Google AI Studio                                               |
| `IA_MODEL`       | no              | Model name. Defaults to `qwen3:8b` (Ollama) or `gemini-3.1-flash-lite` (Gemini) |

The `.env` file is always read from the project root, so the script works no matter which directory you run it from.

Credentials (username/password) are **not** read from `.env` and should not be stored there: they're requested interactively each time the script runs, and the password input is hidden.

### Choosing an AI provider

| | Ollama (default) | Gemini |
|---|---|---|
| Cost | Free, runs on your hardware | Free tier (limited requests per minute/day) |
| Privacy | Nothing leaves your machine | Story content is sent to Google; on the free tier Google may use it to improve its products |
| Hardware | Needs enough RAM/VRAM for the model | None |
| Speed | Depends on your machine | Usually faster |

To try Gemini, set in `.env`:

```env
IA_PROVIDER=gemini
GEMINI_API_KEY=your-key
```

The report makes **one request per story**, so a large sprint range can hit the free tier's per-minute limit; the client waits and retries automatically. Free-tier models and quotas change often: check your current limits in AI Studio and set `IA_MODEL` if the default model is not available to you. Review your company's policy before sending internal user stories to an external service.

## Usage

```bash
python src/main.py
```

Example session:

```
From sprint #: 1
To sprint #: 5
Year of the sprints: 2026
Username / Email: userTest@email.com
Password:
Retrieving authenticated user information...
Retrieving user projects...
Retrieving sprint User Story IDs...
Retrieving assigned User Stories...
Number of stories assigned to user: 2
Generating report with ollama (qwen3:8b)...
Report:
Sprint 1

Durante el periodo reportado, se realizó la historia 01: Tutorial interactivo, donde se
implementó un recorrido guiado e interactivo para usuarios al ingresar al panel, utilizando
la librería Driver.js para destacar componentes de la interfaz, mostrar descripciones claras
de su propósito y funcionamiento, y permitir avanzar, retroceder, omitir o finalizar el
recorrido en cualquier momento. La funcionalidad se diseñó para ejecutarse una única vez por
usuario, siguiendo el flujo definido y las especificaciones de diseño, sin interferir con la
navegación normal del panel ni afectar su funcionamiento, garantizando compatibilidad en
dispositivos soportados.

Durante el periodo reportado, se realizó la historia 2: Edición de datos de facturación
electrónica, donde se implementó un formulario para editar la información de facturación
electrónica con campos obligatorios como tipo de persona, tipo de documento, número de
documento, nombres, apellidos, correo electrónico, teléfono, municipio, departamento y
dirección principal, además de campos opcionales como segundo nombre y segundo apellido. Se
incluyó un componente condicional para la carga del RUT, visible solo cuando el tipo de
persona es jurídica, con restricciones de formato .PDF, .JPG, .PNG o .DOC y peso máximo de
10Mb, y se agregó una validación para asegurar que los datos del RUT coincidan con la
información registrada en el formulario antes de permitir la actualización en la base de
datos.
```

(Shortened example: in a real run each sprint in the range that has stories assigned to you gets its own `Sprint <n>` section.)

(The report is generated in Spanish by default. To change the language, tone or opening sentence, edit `SYSTEM_PROMPT` in `src/ia_connection.py`.)

## Project structure

```
sprint-reporter/
├── src/
│   ├── main.py            # Entry point: loads .env, CLI prompts, orchestration, error handling
│   ├── taiga_client.py    # Taiga API auth, fetching and filtering (+ TaigaAPIError)
│   ├── ia_connection.py   # Description cleanup, system prompt, Ollama/Gemini calls
│   └── utils/
│       └── cli_input.py   # Reusable, validated terminal input helpers
├── telegram-bot/          # Placeholder for the future Telegram bot (see below)
├── .env.example           # Configuration template
├── requirements.txt
└── README.md
```

## Telegram bot (planned)

A Telegram front end (Rust + [teloxide](https://github.com/teloxide/teloxide)) is planned for a later stage. `telegram-bot/` currently holds only the teloxide starter template, which replies to every message by rolling a dice. It is **not** connected to the report generator and is not part of the current scope.

## Known limitations

- A range covers sprints of **one year** only; a range that crosses years (e.g. sprint 20 of 2025 to sprint 2 of 2026) needs two runs.
- Sprints are recognized only by milestone slugs like `sprint-<number>-<year>`; milestones with other names are ignored.
- Each user story is fetched with a separate request, and each one is summarized with a separate AI request, so wide ranges mean many API calls.
- The report is only printed to the terminal.
- The summary quality depends on the model and on how well each story's description is written; the prompt forbids inventing information, but you should still review the output.

## Roadmap

This is an evolving hobby project.

Done:

- [x] Custom exception type for Taiga errors (`TaigaAPIError`)
- [x] Configurable model and request timeouts
- [x] Sprint ranges within a year, with the report grouped by sprint
- [x] Gemini API as an alternative AI provider

Planned next steps:

- [ ] Export the generated report into a template (Word/PDF/Markdown) instead of printing to the terminal
- [ ] Decide on the default AI provider (Ollama vs. Gemini free tier)
- [ ] Telegram bot to request/receive reports on demand (later stage)
- [ ] Unit test suite (Taiga client mocked, description-cleaning logic, prompt formatting)
- [ ] Structured logging instead of `print()`
- [ ] Command-line arguments (`--from 1 --to 5 --year 2026 --provider gemini`) as an alternative to the interactive prompts

Possible features:

- [ ] Pick the sprints from a list, or allow ranges across years
- [ ] A short overall summary per sprint, on top of the per-story paragraphs
- [ ] Fetch a sprint's stories in a single filtered request (`userstories?milestone=<id>`) instead of one request per story
- [ ] Include tasks, story status and story points in the report (e.g. done vs. in progress)
- [ ] Report for a whole team, not only the authenticated user
- [ ] Configurable report language and prompt templates per team
- [ ] Generate summaries in parallel, or stream them as they are produced
- [ ] Cache generated paragraphs so re-running a report doesn't re-query the model
- [ ] Support other LLM backends (any OpenAI-compatible endpoint, llama.cpp, etc.)
- [ ] Packaging as an installable CLI (`pipx install sprint-reporter`)

## Built with

- [Python](https://www.python.org/)
- [Ollama](https://ollama.com/) — local LLM runtime
- [Qwen3](https://ollama.com/library/qwen3) — the default summarization model
- [Gemini API](https://ai.google.dev/gemini-api/docs) — optional cloud provider
- [Taiga API](https://docs.taiga.io/api.html)

## License

MIT — see [LICENSE](LICENSE).