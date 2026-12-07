```
python -m app.memberships.generate_fixtures demo --seed 42 --anchor-date 2026-12-07 --output fixture-data/demo
python -m app.memberships.generate_fixtures scale --seed 42 --anchor-date 2026-12-07 --clients 30000 --output fixture-data/scale
```

```
docker compose run --build --rm --volume "$((Resolve-Path fixture-data/demo).Path):/fixtures:ro" migrate sh -ec 'alembic upgrade head && python -m app.memberships.load_fixtures /fixtures'
docker compose run --build --rm --volume "$((Resolve-Path fixture-data/scale).Path):/fixtures:ro" migrate sh -ec 'alembic upgrade head && python -m app.memberships.load_fixtures /fixtures'
```
