from fastapi import HTTPException
from psycopg import Connection
from psycopg.rows import dict_row

from app.db.db_types import DbRow


def create_booking_record(
        connection: Connection,
        membership_id: int,
        session_id: int,
) -> DbRow:
    with connection.cursor(row_factory=dict_row) as cursor:
        session = cursor.execute("""
            SELECT session_id, start_time, max_participants, status
            FROM sessions
            WHERE session_id = %s
            FOR UPDATE
        """, (session_id,)).fetchone()
        if session is None:
            raise HTTPException(status_code=404, detail="Занятие не найдено")
        if session["status"] != "scheduled":
            raise HTTPException(status_code=409, detail="Занятие недоступно для записи")

        membership = cursor.execute("""
            SELECT check_membership_for_session(%s, %s) AS valid
        """, (membership_id, session["start_time"])).fetchone()
        if membership is None or membership["valid"] is False:
            raise HTTPException(
                status_code=409,
                detail="Абонемент не действует на дату занятия",
            )

        existing = cursor.execute("""
            SELECT booking_id, status
            FROM bookings
            WHERE membership_id = %s AND session_id = %s
        """, (membership_id, session_id)).fetchone()
        if existing is not None and existing["status"] == "confirmed":
            raise HTTPException(
                status_code=409,
                detail="Абонемент уже записан на занятие",
            )

        occupied = cursor.execute("""
            SELECT count(*) AS places
            FROM bookings
            WHERE session_id = %s AND status = 'confirmed'
        """, (session_id,)).fetchone()["places"]
        if occupied >= session["max_participants"]:
            raise HTTPException(status_code=409, detail="Свободных мест нет")

        if existing is not None:
            return cursor.execute("""
                UPDATE bookings
                SET status = 'confirmed', booked_at = now()
                WHERE booking_id = %s
                RETURNING *
            """, (existing["booking_id"],)).fetchone()

        return cursor.execute("""
            INSERT INTO bookings (membership_id, session_id)
            VALUES (%s, %s)
            RETURNING *
        """, (membership_id, session_id)).fetchone()


def cancel_booking_record(connection: Connection, booking_id: int) -> DbRow:
    with connection.cursor(row_factory=dict_row) as cursor:
        booking = cursor.execute("""
            SELECT booking_id, session_id
            FROM bookings
            WHERE booking_id = %s
        """, (booking_id,)).fetchone()
        if booking is None:
            raise HTTPException(status_code=404, detail="Бронь не найдена")

        cursor.execute("""
            SELECT session_id
            FROM sessions
            WHERE session_id = %s
            FOR UPDATE
        """, (booking["session_id"],))

        booking = cursor.execute("""
            SELECT *
            FROM bookings
            WHERE booking_id = %s
            FOR UPDATE
        """, (booking_id,)).fetchone()
        if booking is None:
            raise HTTPException(status_code=404, detail="Бронь не найдена")
        if booking["status"] == "cancelled":
            return booking

        return cursor.execute("""
            UPDATE bookings
            SET status = 'cancelled'
            WHERE booking_id = %s
            RETURNING *
        """, (booking_id,)).fetchone()


def cancel_session_record(connection: Connection, session_id: int) -> DbRow:
    with connection.cursor(row_factory=dict_row) as cursor:
        cursor.execute("SELECT cancel_session(%s)", (session_id,))
        return cursor.execute("""
            SELECT *
            FROM sessions
            WHERE session_id = %s
        """, (session_id,)).fetchone()
