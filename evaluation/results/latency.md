# DPDP Shield · Latency benchmark

## Run and workload

- Application baseline `66af756`. Protocol commit `40b325a`. Run HEAD `61823bfd7e03a2daad45b7c2c5b6ee631ed7ec46`.
- `benchmark_latency.py` SHA-256 `e0464203e54a1dd4b3607e2d2b7e5dde0d559ae837d07c565e34c486c99abce8`.
- MacBookAir10,1, Apple M1, 8 physical cores, 8 GiB RAM. `macOS-27.2.1-arm64-arm-64bit`, `arm64`. Python `3.12.4`.
- fastapi `0.169.1`, starlette `1.11.2`, httpx2 `2.18.3`, anyio `4.16.0`, pydantic `2.14.4`, spacy `3.8.18`, en_core_web_sm `3.8.0`, SQLite `3.45.3`.
- Frozen `development.jsonl` SHA-256 `49e2afab7a61807b99e7d155048ef503479ca18a166ad4ab638a2aa092b50583`. Each worker loaded the same 240 records in source order.
- One native process per configuration, run sequentially at concurrency one. The first 20 records warmed each configuration. Each of the 5 measured passes used the full workload in the same order.
- 60 warm-up calls and 3,600 measured calls, 3,660 calls in total.

Run from the repository root with the existing evaluation environment.

```sh
evaluation/.venv/bin/python -m evaluation.benchmark_latency --output evaluation/results/latency.md
```

## Measurement boundaries

Each request dictionary was prepared before timing. The direct baseline times only the call to the fixed local `mock_chat_completion(payload)` function. Gateway timings cover `TestClient.post` to `/v1/chat/completions`, including TestClient HTTP and framework handling, validation, SQLite consent lookup, scanning, transformation, the mock and reply processing. Hybrid scans requests and replies on CPU with the pinned PERSON model.

Each gateway used one TestClient lifespan, tokenize mode, an empty category policy, and a temporary SQLite database with 30-day retention and an explicit grant for `demo_001` and `support_summary`. Reply checks ran after timing. Direct replies matched the fixed mock response. Gateway calls returned HTTP 200 and a valid assistant response schema. The run retained every integer-nanosecond sample from `perf_counter_ns()`.

## Steady-state latency

Overall median and nearest-rank p95 use the complete raw sample from each configuration. The p95 is the 1,140th sorted observation. Display units are milliseconds.

| Configuration | Warm-up | Measured | Median (ms) | p95 (ms) | Failed calls | Zero durations |
| --- | --- | --- | --- | --- | --- | --- |
| Direct mock | 20 | 1200 | 0.000083 | 0.000084 | 0 | 0 |
| Rules gateway | 20 | 1200 | 0.781 | 0.892 | 0 | 0 |
| Hybrid gateway | 20 | 1200 | 2.806 | 3.122 | 0 | 0 |

### Per-pass median / p95 (ms)

| Pass | Direct mock | Rules gateway | Hybrid gateway |
| --- | --- | --- | --- |
| 1 | 0.000083 / 0.000125 | 0.791 / 0.918 | 2.870 / 3.086 |
| 2 | 0.000083 / 0.000084 | 0.786 / 0.932 | 2.836 / 3.592 |
| 3 | 0.000083 / 0.000084 | 0.775 / 0.873 | 2.776 / 2.977 |
| 4 | 0.000083 / 0.000084 | 0.778 / 0.866 | 2.775 / 3.000 |
| 5 | 0.000083 / 0.000084 | 0.778 / 0.872 | 2.789 / 3.030 |

## Startup observations

Gateway startup times entering the TestClient context until the application lifespan is ready, including SQLite initialization. It excludes client construction, the consent grant, shutdown, and OS process startup. Hybrid startup includes recognizer initialization, timed separately around the loader call, including its startup check. The table shows individual observations.

| Configuration | Gateway startup (ms) | Observations | Recognizer initialization (ms) | Observations |
| --- | --- | --- | --- | --- |
| Direct mock | N/A | 0 | N/A | 0 |
| Rules gateway | 13.714 | 1 | N/A | 0 |
| Hybrid gateway | 746.071 | 1 | 737.532 | 1 |

## Limits

Results apply to this native machine, environment and synthetic development workload. They measure a local mock and sequential in-process requests. Production network latency, external LLMs and concurrent workloads are outside the measurement. Differences from the direct baseline include TestClient, framework and consent costs alongside detector and transformation work.
