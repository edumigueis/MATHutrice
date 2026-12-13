# Eval evidence guide — Eduardo de Almeida Migueis

Fork: <https://github.com/edumigueis/MATHutrice>, branch `question-generation`, PR to `course-2026` (URL in section 5).
Upstream `EPF-MDE/MATHutrice` is read-only for this work. Nothing in this file requires it.

Line numbers are for the branch tip when this file was written; use the function names if a line has moved.
I do not have the written grid for C3.a–C3.f, so section 2 maps by what the code does, not by the grid's letters. Check it against the grid before the Eval.

## 1. C1 — clean bench and the number

| Point | Where |
| --- | --- |
| Smoke test passes, README links it | `docs/smoke-test.md`, `README.md` ("Design" and the smoke-test link) |
| Database seeded when empty | `mathutrice/seed.py`, called from `lifespan` in `mathutrice/app.py` (`seed_missing(engine)`); commit `dac6a53` |
| Architecture Check, zero violations | `uv run tach check` and `uv run python scripts/check_cycles.py`; job `architecture` in `.github/workflows/ci.yml` |
| One violation, one commit | `380fff7` (import cycle `fonctions_python` ↔ `lacune_evaluation`); the red demo is `f9e4139`, removed by `9523f8d` |
| Design Document v1, with questions, assumptions, number, seam | `docs/design-document.md` (v0: `docs/design-document-v0.md`) |

### The fan-out audit, from `POST /session/evaluation`

- **Entry.** `evaluation_endpoint`, `mathutrice/app.py` (`@app.post("/session/evaluation")`, about line 2150). `n = max(5, min(20, n_questions))`; default 10 (`EvaluationRequest`).
- **Calls.** One LLM call per question: `call_mistral`, `mathutrice/fonctions_python/base_generator.py:69-107` (the call at `:86`). The test is split 20/50/30 across three `generate_mixed_test` calls (basique, solide, expert), each QCM / QRO / step-by-step. n=10 gives 10 calls, n=20 gives 20.
- **Retries.** `MAX_RETRIES = 3` (`base_generator.py:35`), only on invalid JSON (`ValueError`). So 10 to 30 calls for n=10, 20 to 60 for n=20.
- **Concurrency.** None: the generators loop one question after another, and the route is `async def` over a blocking client, so the event loop is blocked for the whole test.
- **Timeout.** None set in `mathutrice/llm_client.py`, so the OpenAI SDK default applies: 600 s per request, 2 automatic retries.
- **A 429 or timeout** raises `RateLimitError` / `APITimeoutError`, not `ValueError`, so it escapes `call_mistral`'s loop and the route answers 500.
- **Mistral limits, read 13 December 2026** from the `x-ratelimit-*` response headers of one real call (`ministral-14b-latest`, my free key): **2 requests/min, 40 000 tokens/min**. The Instructor read 30 requests/min on 25 September 2026.
- **The number.** At an assumed 5 s per call: about 50 s for 10 questions, about 100 s for 20, 30 students at once about 25 min for the last. On the 2 requests/min key, 10 questions need at least 5 minutes whatever the code does.
- **The seam.** The question generator, i.e. the one place that asks the LLM for "a question for this competence". It became `mathutrice/question_generation`.

What to be ready to defend: the 60 s assumption is a claim about the product (a student will sit through a spinner for a minute). It holds only with a key of at least 10 requests/min; I asked which key production uses in question 6 of my Design Document (see section 6 for where it was posted); nobody has answered.

## 2. C2 — a Deep Module, its test, CI

| Point | Where |
| --- | --- |
| Interface is one function, listed in `__all__` | `mathutrice/question_generation/__init__.py` |
| What it hides: threads, cap of 4, 30 s timeout, retry on invalid output | `mathutrice/question_generation/_internal/_generate.py` — `generate_questions` (line 33), `_call_with_timeout` (line 9) |
| What it promises, failures included | `docs/spec-question-generation.md`: one result per prompt in order, `None` where a prompt fails, never raises for one prompt |
| Test red first, then green | `f3bbd3f` (test, red), `d4976de` (module, green). Test: `tests/test_question_generation.py::test_ten_questions_from_a_slow_llm_fit_the_budget` asserts the number (10 calls of "10 s" in 60 s, scaled by 1/10) through the interface, with no patched global |
| CI runs the check and the tests | `.github/workflows/ci.yml`, jobs `architecture` and `test`; commits `54b049a`, `85b030a` |
| A red run that caught a violation | the red-demo PR in section 5 |

Honest gaps: the module is not wired into the endpoint, and on a 2 requests/min key a concurrency of 4 would turn most questions into `None`. The module treats a 429 like any other failure.

## 3. C3 — signals in production

All of it is in `mathutrice/production_signals/` (public surface in `__init__.py`: `start_signals`, `report_caught_exception`, `background_job`, `Signals`).

| Point | Where |
| --- | --- |
| Off unless all three settings; refuses on some | `start_signals`, `_internal/_signals.py:86`; tests `test_with_no_setting_posthog_is_off`, `test_with_only_some_settings_...` |
| One client in the lifespan, shut down with the service | `app.py`: `app.state.signals = start_signals()` (line 102), shutdown (line 111) |
| Each request in its own context, identified by the signed-in email | `production_signals_context` middleware, `app.py:183`, defined above the `SessionMiddleware` line so it runs after the session loads; `Signals.request_context` (`_signals.py:57`) |
| Exceptions the code catches and answers for itself are reported | `report_caught_exception(e)` after each `except Exception as e:` in `app.py` (15 places), `fonctions_python/chatbot.py` (3), `type_questions/qro_generator.py` (1); commit `0968fde`. `ValueError` → 400 answers and the `started_at` parse in `app.py` are not reported on purpose: they are the user's input, not a failure |
| Background job named, not anonymous | `run_cleanup_job` (`app.py:91`) wraps `cleanup_old_conversations` in `background_job(...)`; identity `mathutrice-cleanup_old_conversations`, tag `job`; test `test_a_background_job_is_named_not_anonymous` |
| Identity survives a streamed response | test `test_the_signed_in_email_reaches_the_route_and_its_streamed_body` (the chat endpoint streams) |
| Logs to PostHog, request rate vs error count | `Signals._attach_handler` (`_signals.py:47`): OTLP handler on the root logger (INFO) and on every logger whose `propagate` is false, which includes `uvicorn` and `uvicorn.access`, so each request line is a log with the environment tag. Count `uvicorn.access` lines against `$exception` events |
| With the settings unset nothing changes | test `test_a_route_that_raises_still_answers_500_with_posthog_off` |
| Pipeline | `Dockerfile`; `deploy-staging` in `ci.yml` (needs `architecture` and `test`, default branch only); `.github/workflows/promote.yml` (hand-started, builds nothing, skips runs whose staging deploy failed and logs them); `.github/actions/deploy-to-app-service/action.yml` |

Not done, and you have to say so: no Azure resources, GitHub Environments or secrets exist yet, so the deploy and the Promotion have never run, and no event has reached a PostHog project from a deployed service.

### Ready to paste: "One example you will show at the Eval" (C3)

> An exception my code catches is still an error. In `evaluation_endpoint` (`mathutrice/app.py`), a request for an unknown notion raises, the route catches it and answers 500 with a JSON body, and the user sees an error message but my logs stay quiet. I added `report_caught_exception(e)` before that answer (commit 0968fde), so PostHog gets a `$exception` event, tagged with the environment and with the signed-in student's email, and the answer is unchanged. I can show the same request with PostHog off (same 500, nothing sent: test `test_a_route_that_raises_still_answers_500_with_posthog_off`) and on (the event, with my email, in Error tracking). The scheduler's hourly clean-up is reported under its own name, `mathutrice-cleanup_old_conversations`, instead of a random id, so its failures do not read as "1 anonymous user".

## 4. PostHog live demo runbook

Prerequisite (yours): a PostHog EU project and its token. Put the three lines in `.env`, never in a commit:

```sh
POSTHOG_PROJECT_TOKEN=phc_...your token...
POSTHOG_HOST=https://eu.i.posthog.com
POSTHOG_ENVIRONMENT=local
```

1. Start the app (one terminal):
   ```sh
   uv run uvicorn mathutrice.app:app --port 8000
   ```
   Expect the usual startup lines and no `POSTHOG_... missing` error.
2. Sign in as the seeded student and keep the cookie:
   ```sh
   curl -s -c cj -o /dev/null -w "%{http_code}\n" -d "email=eleve@epf.fr" http://localhost:8000/dev/login
   ```
3. Error 1, a caught route error with a user (no LLM call, no quota used):
   ```sh
   curl -s -b cj -H "Content-Type: application/json" \
     -d '{"notion_key":"inexistante","n_questions":5}' http://localhost:8000/session/evaluation
   ```
   Answer: 500 `{"ok":false,"error":"Notion inconnue : inexistante"}`. Repeat it twice more for 3 events.
4. Error 2, a background job error. The app does not need to run for this one:
   ```sh
   uv run python - <<'EOF'
   from dotenv import load_dotenv; load_dotenv()
   from mathutrice.production_signals import start_signals, background_job, report_caught_exception
   signals = start_signals()
   try:
       with background_job("cleanup_old_conversations"):
           raise RuntimeError("demo: the clean-up job failed")
   except RuntimeError as e:
       report_caught_exception(e)   # the real job raises into the context too
   signals.shutdown()               # flushes before the process exits
   EOF
   ```
5. A log line your own action wrote: step 3's request writes a `uvicorn.access` line. Logs are batched: wait a minute.
6. In PostHog (EU): Error tracking, filter `environment = local`. You should see the 500s from step 3 with `eleve@epf.fr`, and the one from step 4 under `mathutrice-cleanup_old_conversations`. Logs: filter by `deployment.environment = local`.
7. Rate against errors, in the SQL editor:
   ```sql
   SELECT properties.$exception_issue_id AS issue, any(properties.$exception_types) AS types,
          count() AS exceptions, count(DISTINCT distinct_id) AS users,
          min(timestamp) AS first_seen, max(timestamp) AS last_seen
   FROM events
   WHERE event = '$exception' AND properties.environment = 'local'
   GROUP BY issue ORDER BY exceptions DESC
   ```
8. Clean up: `rm cj`.

The staging proof the Lab asks for (a temporary raising route on the deployed app, then promoting) is yours to do once the Azure resources exist.

## 5. Pull requests and commits

- Main PR (fork, `question-generation` → `course-2026`): <https://github.com/edumigueis/MATHutrice/pull/1>. `architecture` and `test` green: <https://github.com/edumigueis/MATHutrice/actions/runs/49121399323>; `deploy-staging` skipped, as it must be on a pull request.
- Red architecture PR (a private import, closed, not merged): <https://github.com/edumigueis/MATHutrice/pull/2>. `architecture` red, `test` green: <https://github.com/edumigueis/MATHutrice/actions/runs/49121411036>.
- Not done: the Lab 2 red-then-green pull request for the test, the ruleset requiring `architecture` and `test`, and making the clean bench the default branch in Settings. Those are fork settings and yours. To keep PRs mergeable I merged `course-2026` into `question-generation` with the `ours` strategy (commit `6c5c0da`): its first Lab 1 attempt is superseded by the clean bench.

Commits on top of the clean bench (oldest first): `4aaab4a` `f9e4139` `acc5194` `f3bbd3f` `d4976de` `9523f8d` `85b030a` `54b049a` `dd3e55e` `4d1b992` (earlier work), then `8b294eb` `2259111` `d12e530` (design docs), `10f497f` `ea32876` `ef09654` `e418604` (deploy), `75f191f` `7ca0c54` `0968fde` `1fe2453` `31104c0` (PostHog).

## 6. Things I did on upstream before being told it is read-only

Before the instruction that upstream is read-only, I created `EPF-MDE/MATHutrice#108` (Design Document) and `#109` (Spec), and posted comments on `#108` and `#40`. They are still there. If you want them gone, you do it (`gh issue close 109 --repo EPF-MDE/MATHutrice`, or from the web page); I have not touched upstream since.
