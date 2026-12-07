TABLE_COLUMNS = {
    "clients": (
        "client_id", "first_name", "last_name", "birth_date", "phone", "email", "registered_at",
    ),
    "client_profiles": ("client_id", "height", "weight", "fitness_goal", "fitness_level", "updated_at"),
    "membership_plans": ("plan_id", "name", "description", "price", "duration_days", "visit_limit", "is_active"),
    "memberships": (
        "membership_id", "client_id", "plan_id", "start_date", "end_date",
        "purchased_price", "granted_visit_limit", "status",
    ),
    "payments": ("payment_id", "membership_id", "amount", "payment_date", "payment_method", "status"),
    "visits": ("visit_id", "membership_id", "check_in", "check_out"),
}
