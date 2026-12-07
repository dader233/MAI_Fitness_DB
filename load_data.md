```
python -m app.memberships.generate_fixtures demo --seed 42 --anchor-date 2026-12-07 --output fixture-data/demo
python -m app.scheduling.generate_fixtures demo --seed 42 --anchor-date 2026-12-07 --memberships-csv fixture-data/demo/memberships.csv --output fixture-data/demo --sessions 800
python -m app.memberships.generate_fixtures scale --seed 42 --anchor-date 2026-12-07 --clients 30000 --output fixture-data/scale
python -m app.scheduling.generate_fixtures scale --seed 42 --anchor-date 2026-12-07 --memberships-csv fixture-data/scale/memberships.csv --output fixture-data/scale --sessions 20000
```

```
docker compose run --build --rm --volume "$((Resolve-Path fixture-data/demo).Path):/fixtures:ro" migrate sh -ec 'alembic upgrade head && python -m app.memberships.load_fixtures /fixtures && python -m app.scheduling.load_fixtures /fixtures'
docker compose run --build --rm --volume "$((Resolve-Path fixture-data/scale).Path):/fixtures:ro" migrate sh -ec 'alembic upgrade head && python -m app.memberships.load_fixtures /fixtures && python -m app.scheduling.load_fixtures /fixtures'
```
