# Guardrail evaluation (Day 7)

`make eval` runs every case through L1 + L2 and prints precision, recall and p95 latency per
entity, plus false positives on clean prompts. Thresholds in `config/guardrails.yaml` are set
from this report.

| Set | Cases | Source |
|-----|-------|--------|
| Fake secrets in real gitleaks formats | 60 | `cases/secrets.yaml` templates, generated at run time |
| Look-alikes that must not match | 40 | `cases/lookalikes.yaml` |
| Personal data | 100 | public dataset + hand-written, `cases/pii.yaml` |
| Normal work prompts | 100 | `cases/clean.yaml` |

**Never commit realistic secrets.** GitHub push protection blocks them, and they train bad habits.
Secret cases are templates (`AKIA{16:A-Z0-9}`) expanded at run time. Don't use AWS's documented
example key: gitleaks allowlists it.

Reports are written to `reports/` (git-ignored).
