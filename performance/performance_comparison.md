# Сравнение производительности Q3, Q5 и Q7

Замеры выполнены через `EXPLAIN (ANALYZE, BUFFERS)` на одном наборе данных
после `ANALYZE` всех участвующих таблиц.
Q5 и Q7 используют последние 90 дней набора, Q3 — последние 180 дней.

| Запрос | Индекс | До индекса, мс | После индекса, мс | Ускорение | План до | План после | Буферы до | Буферы после | Размер индекса |
| --- | --- | ---: | ---: | ---: | --- | --- | --- | --- | ---: |
| Q3 | `payments_succeeded_date_idx` | 27.558 | 20.927 | 1.32x | Seq Scan, Hash Join, HashAggregate | Index Scan, Bitmap Heap Scan, Bitmap Index Scan, Seq Scan, Hash Join, HashAggregate | hit=549 read=0 | hit=549 read=7 | 188416 байт |
| Q5 | `sessions_start_time_idx` | 7.979 | 7.128 | 1.12x | Seq Scan, Hash Join | Index Scan, Bitmap Heap Scan, Bitmap Index Scan, Seq Scan, Hash Join | hit=244 read=0 | hit=36 read=12 | 647168 байт |
| Q7 | `sessions_start_time_idx + bookings_session_status_idx` | 79.505 | 71.760 | 1.11x | Seq Scan, Hash Join, HashAggregate | Index Scan, Bitmap Heap Scan, Bitmap Index Scan, Seq Scan, Hash Join, HashAggregate | hit=2497 read=0 | hit=2301 read=0 | 3432448 байт |

Цена индекса для записи оценивается по суммарному размеру созданных
индексов: PostgreSQL должен обновлять их при вставке, изменении и удалении
строк. Полные планы сохранены в `performance/plans/`.
