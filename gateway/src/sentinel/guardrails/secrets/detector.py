"""L1 secrets: gitleaks rules from `rules.yaml` + entropy check near words like key/token (Day 5).

In process, target < 2 ms. Fails closed: if the rules cannot load, the gateway does not start.
"""
