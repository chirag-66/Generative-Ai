import datetime
import database

USER_ID = 1  # change if testing a different account

database.init_db()

checkin_id = database.create_pending_checkin(USER_ID, "HIGH", "Manual instant-test check-in")

backdated_time = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=20)).isoformat()

conn = database.get_conn()
conn.execute(
    "UPDATE pending_checkins SET triggered_at = ? WHERE id = ?",
    (backdated_time, checkin_id)
)
conn.commit()
conn.close()

print(f"Created pending check-in #{checkin_id} for user {USER_ID}, backdated to {backdated_time}")
print("The scheduler should pick this up as overdue within ~60 seconds.")
print("Watch your uvicorn terminal now.")
