# Param compare v1 - technical plan

Modified / created areas:
- brain/services/param_compare/*
- brain/main.py -> router mount snippet
- brain/requirements.txt -> append dependencies
- brain/Dockerfile -> playwright system deps and browser install
- docker-compose.param-compare.override.yml
- .env.param_compare.append

Tests:
- unit: selectors, canonicalizer, similarity, workbook selection
- integration: /param-compare/health, /start, /resume, /download
