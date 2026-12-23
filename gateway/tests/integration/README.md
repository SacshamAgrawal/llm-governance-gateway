# Integration tests

Run against the real Compose services (Redis, Presidio, Ollama). Mark each test with
`@pytest.mark.integration`; they are skipped in the image's test stage.

First suites: budget Lua scripts under 20 parallel requests (Day 4), fallback with
`ollama-primary` stopped (Day 3), Presidio down still blocks secrets (Day 6).
