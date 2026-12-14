# Eval evidence guide — Eduardo de Almeida Migueis

Fork: <https://github.com/edumigueis/MATHutrice>, branch `question-generation`, PR to `course-2026` (URL in section 5).
Upstream `EPF-MDE/MATHutrice` is read-only for this work. Nothing in this file requires it.

Code is referenced by file and function name, or by a link pinned to commit `089caeb` (the commit that wires the module into the route). No line numbers: they move.
I do not have the written grid for C3.a–C3.f, so section 2 maps by what the code does, not by the grid's letters. Check it against the grid before the Eval.

## 0. Answers for the Eval, C1.a to C1.e

### C1.a — the requirement, the design choice, why 60 s

- **Requirement** (Design Document, issue #108, section 4): *10 questions in at most 60 s, even if each LLM call takes 10 s.*
- **Design choice:** at most **4 LLM calls at once** (`max_concurrency=4`, with a 30 s timeout per call and 3 attempts), inside the `question_generation` module.
- **How 60 s forced it:** sequential, 10 calls of 10 s take 100 s, over the budget; with 4 at once it is ⌈10/4⌉ = 3 rounds of 10 s = 30 s, which leaves room for one retry round (40 s) under 60 s. 2 at once gives 50 s with no room to retry, so 4 is the smallest cap I can defend.
- **Why 60 s and not #67's 5 min:** 5 min is where a student *gives up* (assumption D of the Group's Design Document, #67), the edge of failure. 60 s is where the page *feels broken* with a spinner (my product assumption, question 1 of #108), so it is the target I design for; 5 min stays the ceiling behind it. At 5 min, plain sequential code (100 s) would already fit, and no concurrency would be needed.

### C1.b — assumptions, code facts, the calculation with a measured value

Assumptions:
- One call takes about 2.3 s **(measured, replaces the 5 s placeholder)**; 5 % of answers are invalid JSON and retried once; the test is 10 questions (the default).

Code facts (links pinned to commit `089caeb`):
- n=10 splits 2 / 5 / 3 by level into 10 prompts: [`evaluation_endpoint`](https://github.com/edumigueis/MATHutrice/blob/089caeb2f68ab00ae49b8b3104d734b339cad1cd/mathutrice/app.py).
- All 10 prompts go in one batch, capped at 4 in flight, 30 s per call, 3 attempts on invalid output: [`generate_questions`](https://github.com/edumigueis/MATHutrice/blob/089caeb2f68ab00ae49b8b3104d734b339cad1cd/mathutrice/question_generation/_internal/_generate.py), called by [`generate_evaluation_test`](https://github.com/edumigueis/MATHutrice/blob/089caeb2f68ab00ae49b8b3104d734b339cad1cd/mathutrice/fonctions_python/main.py).
- The default per-call timeout and retries of the SDK are still the library's (no setting in [`llm_client.py`](https://github.com/edumigueis/MATHutrice/blob/089caeb2f68ab00ae49b8b3104d734b339cad1cd/mathutrice/llm_client.py)); the module's 30 s caps what the caller waits.

Measurement, **14 December 2026**, `ministral-14b-latest`, my free key, from this branch at `089caeb`:
- 3 single QCM calls, 35 s apart (so no rate limit): 4.2 s, 1.6 s, 1.1 s, **average 2.33 s**.
- One 10-prompt batch through the wired code (`generate_evaluation_test`: 1+1, 3+2, 2+1 QCM/QRO, no step-by-step): **8.6 s elapsed, 12 calls, 0 of 10 questions delivered**, per-call average 2.71 s (min 1.6 s, max 6.7 s). Not a valid latency figure: the key allows **2 requests/min**, so most calls came back 429 (`RateLimitError`, logged as "question abandoned"), and others returned invalid JSON (unescaped LaTeX backslashes, as in #67). The 429s are fast failures, which is why this average sits near the single-call one.

Calculation with the measured 2.3 s:

| Case | Calls | Rounds | Wait |
| --- | --- | --- | --- |
| Sequential (old code) | 10 | 10 | 10 × 2.3 s ≈ **23 s** |
| 4 at once, no retry | 10 | 3 | 3 × 2.3 s ≈ **7 s** |
| 4 at once, one retry round | 10 + a few | 4 | 4 × 2.3 s ≈ **9 s** |
| The Spec's worst case, 10 s per call, 4 at once, one retry round | 10 + a few | 4 | 4 × 10 s = **40 s ≤ 60 s** |

So on a key that lets the calls through, the budget holds with a wide margin. **On my key it does not:** 2 requests/min means 10 calls take at least 5 min whatever the concurrency, and the batch above delivered nothing. The budget needs a key with at least 10 requests/min (20 for a 2× margin): that is the open product-owner question 6.

### C1.c — why `generate_questions` earns its place

- **Locality.** Everything that can go wrong with a slow LLM is in one file, `mathutrice/question_generation/_internal/_generate.py`: the cap (`max_workers`), the timeout (`_call_with_timeout`), the retry on `ValueError`. Concrete fact: before, the retry loop was in `call_mistral` and the sequential loop was copied in `generate_qcm_test`, `generate_qro_test` and `generate_steps_test`; to change the concurrency or the timeout I would have edited four places. Now it is one, and the 429 handling I would add next also goes there.
- **Leverage.** One function of one line of interface (`generate_questions(prompts, llm, parse, *, max_concurrency, call_timeout, max_attempts)`) serves all three formats: `generate_evaluation_test` hands it QCM, QRO and step-by-step prompts together, in one batch, and gets one result per prompt in order. The route learned nothing about threads.
- **Wired:** `POST /session/evaluation` (`evaluation_endpoint`, `mathutrice/app.py`) calls `generate_evaluation_test` (`mathutrice/fonctions_python/main.py`), which calls `generate_questions`. Tests: `tests/test_evaluation_route.py`.

### C1.d — why the test goes through the interface

`test_ten_questions_from_a_slow_llm_fit_the_budget` (`tests/test_question_generation.py`) calls `generate_questions` with a fake `llm` that sleeps ("10 s", scaled to 1 s) and asserts what the *Spec promises*: 10 results, in prompt order, in under the 60 s budget (6 s scaled). It does not count threads, look at the pool or time `_call_with_timeout`, so I can replace the thread pool with `asyncio` or a different cap and the test still says whether the requirement holds; a test of internals would break on that refactor and say nothing about the student's wait. The slow fake also makes the number checkable without a key or a network: the sequential version (10 s) fails it, the 4-at-once one (3 s) passes.

### C1.e — what the student sees, and one thing left out

1. **What the student sees when the 2 requests/min limit is hit** (`generate_questions` gives `None` for the failed prompts; checked by `tests/test_evaluation_route.py`):
   - **Every question failed:** `POST /session/evaluation` answers **503** `{"ok": false, "error": "Le service de génération est saturé ou indisponible. Aucune question n'a pu être créée : réessayez dans une minute."}`. On the page, the loading card's title becomes **"Erreur : Le service de génération est saturé ou indisponible. Aucune question n'a pu être créée : réessayez dans une minute."**; the spinner stays and there is no retry button (they reload the page). Before this change, an empty list would have sent them straight to the results screen with 0 questions.
   - **Some questions failed:** the test is **shorter** and a browser alert says "N question(s) n'ont pas pu être générées (service saturé). Votre test en compte M." The route returns `n_missing` for this.
2. **Left out from #109's "Out of scope": making the endpoint non-blocking for other users.** `evaluation_endpoint` is `async def` and calls blocking code, so the event loop is held while the batch runs (about 7 s typical now, 23 s before): other students' pages and chat wait. I left it out because the acceptance criterion is one student's wait for their own test, and the fix changes how the route runs (a threadpool or a plain `def`), which deserves its own test. **Trigger to add it:** the 30 concurrent students of question 2, or the first time a second user's request stalls during someone's evaluation (visible in PostHog as slow `uvicorn.access` lines while an evaluation runs).

## 1. C1 — clean bench and the number

| Point | Where |
| --- | --- |
| Smoke test passes, README links it | `docs/smoke-test.md`, `README.md` ("Design" and the smoke-test link) |
| Database seeded when empty | `mathutrice/seed.py`, called from `lifespan` in `mathutrice/app.py` (`seed_missing(engine)`); commit `dac6a53` |
| Architecture Check, zero violations | `uv run tach check` and `uv run python scripts/check_cycles.py`; job `architecture` in `.github/workflows/ci.yml` |
| One violation, one commit | `380fff7` (import cycle `fonctions_python` ↔ `lacune_evaluation`); the red demo is `f9e4139`, removed by `9523f8d` |
| Design Document v1, with questions, assumptions, number, seam | `docs/design-document.md` (v0: `docs/design-document-v0.md`) |

### The fan-out audit, from `POST /session/evaluation`

- **Entry.** `evaluation_endpoint`, `mathutrice/app.py` (`@app.post("/session/evaluation")`). `n = max(5, min(20, n_questions))`; default 10 (`EvaluationRequest`).
- **Calls.** One LLM call per question: `call_mistral`, `mathutrice/fonctions_python/base_generator.py` (the call is now `call_llm`, used by the module; `call_mistral` is the old sequential path, still used by the practice and positioning sessions). The test is split 20/50/30 across three `generate_mixed_test` calls (basique, solide, expert), each QCM / QRO / step-by-step. n=10 gives 10 calls, n=20 gives 20.
- **Retries.** `MAX_RETRIES = 3` (`base_generator.py`), only on invalid JSON (`ValueError`). So 10 to 30 calls for n=10, 20 to 60 for n=20.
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
| What it hides: threads, cap of 4, 30 s timeout, retry on invalid output | `mathutrice/question_generation/_internal/_generate.py` — `generate_questions`, `_call_with_timeout` |
| What it promises, failures included | `docs/spec-question-generation.md`: one result per prompt in order, `None` where a prompt fails, never raises for one prompt |
| Test red first, then green | `f3bbd3f` (test, red), `d4976de` (module, green). Test: `tests/test_question_generation.py::test_ten_questions_from_a_slow_llm_fit_the_budget` asserts the number (10 calls of "10 s" in 60 s, scaled by 1/10) through the interface, with no patched global |
| CI runs the check and the tests | `.github/workflows/ci.yml`, jobs `architecture` and `test`; commits `54b049a`, `85b030a` |
| A red run that caught a violation | the red-demo PR in section 5 |

The module is wired: `evaluation_endpoint` calls `generate_evaluation_test` (`mathutrice/fonctions_python/main.py`), which sends every prompt of the test through one `generate_questions` batch; tests in `tests/test_evaluation_route.py`.

Honest gap: on a 2 requests/min key a concurrency of 4 turns most questions into `None` (measured, section 0, C1.b). The module treats a 429 like any other failure.

## 3. C3 — signals in production

All of it is in `mathutrice/production_signals/` (public surface in `__init__.py`: `start_signals`, `report_caught_exception`, `background_job`, `Signals`).

| Point | Where |
| --- | --- |
| Off unless all three settings; refuses on some | `start_signals`, `_internal/_signals.py`; tests `test_with_no_setting_posthog_is_off`, `test_with_only_some_settings_...` |
| One client in the lifespan, shut down with the service | `app.py`, `lifespan`: `app.state.signals = start_signals()`, and its shutdown |
| Each request in its own context, identified by the signed-in email | `production_signals_context` middleware (`app.py`), defined above the `SessionMiddleware` line so it runs after the session loads; `Signals.request_context` (`_signals.py`) |
| Exceptions the code catches and answers for itself are reported | `report_caught_exception(e)` after each `except Exception as e:` in `app.py` (15 places), `fonctions_python/chatbot.py` (3), `type_questions/qro_generator.py` (1); commit `0968fde`. `ValueError` → 400 answers and the `started_at` parse in `app.py` are not reported on purpose: they are the user's input, not a failure |
| Background job named, not anonymous | `run_cleanup_job` (`app.py`) wraps `cleanup_old_conversations` in `background_job(...)`; identity `mathutrice-cleanup_old_conversations`, tag `job`; test `test_a_background_job_is_named_not_anonymous` |
| Identity survives a streamed response | test `test_the_signed_in_email_reaches_the_route_and_its_streamed_body` (the chat endpoint streams) |
| Logs to PostHog, request rate vs error count | `Signals._attach_handler` (`_signals.py`): OTLP handler on the root logger (INFO) and on every logger whose `propagate` is false, which includes `uvicorn` and `uvicorn.access`, so each request line is a log with the environment tag. Count `uvicorn.access` lines against `$exception` events |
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
- Ruleset: `course-2026 requires architecture and test` (id 29482758, created 14 December 2026 with `gh api`): a pull request is required and `architecture` and `test` must pass before merging into `course-2026`.
- Not done: the Lab 2 red-then-green pull request for the test, and making the clean bench the default branch in Settings. Those are fork settings and yours. To keep PRs mergeable I merged `course-2026` into `question-generation` with the `ours` strategy (commit `6c5c0da`): its first Lab 1 attempt is superseded by the clean bench.

Commits on top of the clean bench (oldest first): `4aaab4a` `f9e4139` `acc5194` `f3bbd3f` `d4976de` `9523f8d` `85b030a` `54b049a` `dd3e55e` `4d1b992` (earlier work), then `8b294eb` `2259111` `d12e530` (design docs), `10f497f` `ea32876` `ef09654` `e418604` (deploy), `75f191f` `7ca0c54` `0968fde` `1fe2453` `31104c0` (PostHog).

## 6. Things I did on upstream before being told it is read-only

Before the instruction that upstream is read-only, I created `EPF-MDE/MATHutrice#108` (Design Document) and `#109` (Spec), and posted comments on `#108` and `#40`. They are still there. If you want them gone, you do it (`gh issue close 109 --repo EPF-MDE/MATHutrice`, or from the web page); I have not touched upstream since.

## 7. C3.a to C3.f mapped to code

The written grid for C3.a–C3.f is not in the repository; I do not have it. The letters below follow the order of the Lab 3 asks and are **my reading**: check them against the grid and swap the letters if it orders them differently. The files are exact.

| Competency (my reading) | Where in the code | Test |
| --- | --- | --- |
| **C3.a** Signals off unless configured; refuses on partial settings | `start_signals` in `mathutrice/production_signals/_internal/_signals.py`, re-exported by `mathutrice/production_signals/__init__.py`; called in `lifespan` (`mathutrice/app.py`) | `test_with_no_setting_posthog_is_off`, `test_with_only_some_settings_...` |
| **C3.b** Errors the code catches are still reported | `report_caught_exception` after each `except Exception as e:` in `mathutrice/app.py` (including `evaluation_endpoint`), `fonctions_python/chatbot.py`, `type_questions/qro_generator.py` | `test_a_route_that_raises_still_answers_500_with_posthog_off` |
| **C3.c** Each request carries who made it | HTTP middleware `production_signals_context` in `mathutrice/app.py` and `Signals.request_context` | `test_the_signed_in_email_reaches_the_route_and_its_streamed_body` |
| **C3.d** Background work has a name, not an anonymous id | `run_cleanup_job` in `mathutrice/app.py`, wrapping `cleanup_old_conversations` in `background_job(...)` (`mathutrice-cleanup_old_conversations`) | `test_a_background_job_is_named_not_anonymous` |
| **C3.e** Logs reach PostHog; request rate against error count | `Signals._attach_handler` (OTLP handler on the root, `uvicorn` and `uvicorn.access` loggers); SQL in section 4 step 7 | `test_with_all_three_it_logs_through_the_handler_until_shutdown` |
| **C3.f** Deployed through a pipeline that gates on the checks | `.github/workflows/ci.yml` (`deploy-staging`), `.github/workflows/promote.yml`, `.github/actions/deploy-to-app-service/action.yml`, `Dockerfile` | **Not run yet**: needs the Azure resources and GitHub Environments |

## 8. Ready to paste into the course platform

### C1

**A note saying what to read:**

> Read section 0 of `EVAL_EVIDENCE_GUIDE.md` (C1.a to C1.e) on branch `question-generation` of github.com/edumigueis/MATHutrice, and the Design Document v1 (issue #108 upstream; `docs/design-document.md` in the fork). The requirement is 10 questions in at most 60 s even at 10 s per call; C1.b has the calculation with the latency I measured on 14 December 2026 (2.3 s per call).

**One example you will show at the Eval:**

> The number. With 10 calls of 10 s, sequential code takes 100 s and fails my 60 s budget; `generate_questions` with 4 calls at once takes 3 rounds, 30 s. I will run `tests/test_question_generation.py::test_ten_questions_from_a_slow_llm_fit_the_budget`, then show what my real key does: 2 requests per minute, so a real 10-question batch delivered 0 questions in 8.6 s, and the page says "réessayez dans une minute" instead of showing an empty test.

### C2

**A note saying what to read:**

> `mathutrice/question_generation/__init__.py` (the whole interface: one function), then `docs/spec-question-generation.md` (what it promises, failures included), then `.github/workflows/ci.yml` (jobs `architecture` and `test`) and pull request #1 of github.com/edumigueis/MATHutrice, where the same two checks are required by a ruleset on `course-2026`.

**One example you will show at the Eval:**

> A blocked merge. The red pull request #2 added a private import (`_internal`) across a package boundary: `architecture` went red, `test` stayed green, and the ruleset `course-2026 requires architecture and test` keeps it from merging. Screenshot of the blocked button, and the red run: https://github.com/edumigueis/MATHutrice/actions/runs/49121411036

### C3

**A note saying what to read:**

> `mathutrice/production_signals/` (`__init__.py`, then `_internal/_signals.py`), the `production_signals_context` middleware and `run_cleanup_job` in `mathutrice/app.py`, and sections 3, 4 and 7 of `EVAL_EVIDENCE_GUIDE.md`.

**One example you will show at the Eval:**

> An exception my code catches is still an error. In `evaluation_endpoint` (`mathutrice/app.py`), a request for an unknown notion raises, the route catches it and answers 500 with a JSON body, and the user sees an error message but my logs stay quiet. I added `report_caught_exception(e)` before that answer (commit 0968fde), so PostHog gets a `$exception` event, tagged with the environment and with the signed-in student's email, and the answer is unchanged. With PostHog off the same request gives the same 500 and sends nothing (test `test_a_route_that_raises_still_answers_500_with_posthog_off`); with it on, the event with my email is in Error tracking. The scheduler's hourly clean-up is reported under its own name, `mathutrice-cleanup_old_conversations`, not "1 anonymous user".
