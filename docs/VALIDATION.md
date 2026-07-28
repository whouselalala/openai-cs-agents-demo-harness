# Validation report

Validation date: 2026-07-28

## Automated tests

Command:

```bash
python -m pytest -q
```

Result:

```text
10 passed
```

Covered scenarios:

1. local health check;
2. metrics endpoint;
3. simple flight query and direct specialist routing;
4. complex disruption request creates three approvals;
5. all approvals resume and execute three idempotent tools;
6. repeated approval cannot duplicate writes;
7. rejected cancellation performs no write;
8. out-of-scope request is rejected by Triage;
9. complex request classification and risk detection;
10. rejected rebooking blocks dependent seat assignment while independent compensation continues.

## Smoke test

Command:

```bash
python scripts/smoke_test.py
```

Result: passed.

## Process-level HTTP test

The application was started with `python run.py` and verified through real HTTP calls:

- `GET /api/health` returned `healthy`;
- `GET /` returned the management UI;
- `POST /api/chat` returned a successful Flight Information Agent run.

## Static validation

Command:

```bash
python -m compileall -q app tests scripts
```

Result: passed.

## Optional integration scope

The deterministic/local path was executed end to end in the build environment. The OpenAI
and MCP packages are pinned in `requirements.txt`, and their integration code follows the
current SDK interfaces, but a live OpenAI API call and a two-process MCP test require package
installation, external network access and an API key in the target environment.
