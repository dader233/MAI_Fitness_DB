Q5_SCHEDULE = """
SELECT
    s.session_id,
    s.start_time,
    s.end_time,
    t.trainer_id,
    t.first_name || ' ' || t.last_name AS trainer_name,
    a.activity_type_id,
    a.name AS activity_name,
    h.hall_id,
    h.name AS hall_name,
    s.max_participants,
    s.status
FROM sessions AS s
JOIN trainers AS t ON t.trainer_id = s.trainer_id
JOIN activity_types AS a
  ON a.activity_type_id = s.activity_type_id
JOIN halls AS h ON h.hall_id = s.hall_id
WHERE s.start_time >= %(start_from)s
  AND s.start_time < %(start_to)s
  AND (%(trainer_id)s::bigint IS NULL OR s.trainer_id = %(trainer_id)s)
  AND (
      %(activity_type_id)s::bigint IS NULL
      OR s.activity_type_id = %(activity_type_id)s
  )
  AND (%(hall_id)s::bigint IS NULL OR s.hall_id = %(hall_id)s)
ORDER BY s.start_time, s.session_id
"""


Q6_FREE_SESSIONS = """
WITH session_places AS (
    SELECT
        s.session_id,
        s.start_time,
        s.end_time,
        t.first_name || ' ' || t.last_name AS trainer_name,
        h.name AS hall_name,
        a.name AS activity_name,
        s.max_participants,
        count(b.booking_id) FILTER (
            WHERE b.status = 'confirmed'
        ) AS booked_places
    FROM sessions AS s
    JOIN trainers AS t ON t.trainer_id = s.trainer_id
    JOIN halls AS h ON h.hall_id = s.hall_id
    JOIN activity_types AS a
      ON a.activity_type_id = s.activity_type_id
    LEFT JOIN bookings AS b ON b.session_id = s.session_id
    WHERE s.start_time >= %(start_from)s
      AND s.start_time < %(start_to)s
      AND s.status = 'scheduled'
    GROUP BY
        s.session_id,
        s.start_time,
        s.end_time,
        t.first_name,
        t.last_name,
        h.name,
        a.name,
        s.max_participants
    HAVING count(b.booking_id) FILTER (
        WHERE b.status = 'confirmed'
    ) < s.max_participants
)
SELECT
    session_id,
    start_time,
    end_time,
    trainer_name,
    hall_name,
    activity_name,
    max_participants,
    booked_places,
    max_participants - booked_places AS free_places
FROM session_places
ORDER BY start_time, session_id
"""


Q7_HALL_WEEKLY_LOAD = """
WITH session_places AS (
    SELECT
        s.session_id,
        s.hall_id,
        date_trunc(
            'week',
            s.start_time AT TIME ZONE 'Europe/Moscow'
        )::date AS week_start,
        s.max_participants,
        count(b.booking_id) FILTER (
            WHERE b.status = 'confirmed'
        )::integer AS booked_places
    FROM sessions AS s
    LEFT JOIN bookings AS b ON b.session_id = s.session_id
    WHERE s.status IN ('scheduled', 'completed')
      AND s.start_time >= %(start_from)s
      AND s.start_time < %(start_to)s
    GROUP BY
        s.session_id,
        s.hall_id,
        s.start_time,
        s.max_participants
),
weekly_places AS (
    SELECT
        hall_id,
        week_start,
        sum(max_participants)::bigint AS total_places,
        sum(booked_places)::bigint AS booked_places
    FROM session_places
    GROUP BY hall_id, week_start
)
SELECT
    w.hall_id,
    h.name AS hall_name,
    w.week_start,
    w.booked_places,
    w.total_places,
    round(
        w.booked_places::numeric / NULLIF(w.total_places, 0),
        4
    ) AS load_ratio
FROM weekly_places AS w
JOIN halls AS h ON h.hall_id = w.hall_id
ORDER BY w.week_start, h.name, w.hall_id
"""


Q8_TRAINER_RATING = """
WITH trainer_bookings AS (
    SELECT
        t.trainer_id,
        t.first_name || ' ' || t.last_name AS trainer_name,
        count(b.booking_id) FILTER (
            WHERE b.status = 'confirmed'
        )::integer AS confirmed_bookings
    FROM trainers AS t
    LEFT JOIN sessions AS s
      ON s.trainer_id = t.trainer_id
     AND s.start_time >= %(start_from)s
     AND s.start_time < %(start_to)s
     AND s.status IN ('scheduled', 'completed')
    LEFT JOIN bookings AS b ON b.session_id = s.session_id
    GROUP BY t.trainer_id, t.first_name, t.last_name
),
ranked_trainers AS (
    SELECT
        trainer_id,
        trainer_name,
        confirmed_bookings,
        dense_rank() OVER (
            ORDER BY confirmed_bookings DESC
        ) AS rating_place
    FROM trainer_bookings
)
SELECT *
FROM ranked_trainers
ORDER BY rating_place, trainer_name, trainer_id
"""
