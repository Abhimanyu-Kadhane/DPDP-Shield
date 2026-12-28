# DPDP Shield

DPDP Shield is a self-hosted privacy gateway project for text chat.

## Set up on macOS

Use Python 3.12. From the project root, create a virtual environment and install the pinned dependencies.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## Run locally

```sh
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

The server listens on `127.0.0.1:8000` with request access logging disabled.

## Run the test

```sh
python -m pytest
```

## Current limitations

The application starts with API documentation disabled and no HTTP routes. The chat completions endpoint, request validation, and provider forwarding are not implemented yet. The built-in mock is callable directly in Python and returns a fixed synthetic reply.
