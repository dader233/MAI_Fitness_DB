Запрос Q3
360 000 платежей, из них 288 000 успешных, 24 000 абонементов и 12 тарифов. Период с 01.05.2024 по 01.07.2024, конец исключается

создается индекс `payments_succeeded_date_idx` по `payment_date` для `status = 'succeeded'`

```bash
docker compose run --build --rm -T --volume "${PWD}/performance:/project/performance" migrate python -m performance.benchmark_q3
```
