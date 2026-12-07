TABLE_COLUMNS = {
    "trainers": (
        "trainer_id", "first_name", "last_name", "phone",
        "hire_date", "description", "is_active",
    ),
    "activity_types": (
        "activity_type_id", "name", "description", "difficulty_level",
    ),
    "trainer_activity_types": ("trainer_id", "activity_type_id"),
    "halls": ("hall_id", "name", "capacity", "description", "is_active"),
    "sessions": (
        "session_id", "trainer_id", "activity_type_id", "hall_id",
        "start_time", "end_time", "max_participants", "status",
    ),
    "bookings": (
        "booking_id", "membership_id", "session_id", "booked_at", "status",
    ),
}
