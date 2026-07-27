from apscheduler.schedulers.background import BackgroundScheduler

import database
import notifications

CHECKIN_GRACE_MINUTES = 15  # how long to wait for a response before auto-escalating


def check_for_silent_users():
    """
    Runs periodically. Finds any pending safety check-in older than the grace
    period that the user never responded to, and automatically notifies their
    emergency contacts.
    """
    overdue = database.get_unresolved_checkins_older_than(CHECKIN_GRACE_MINUTES)

    for checkin in overdue:
        user_id = checkin["user_id"]
        location = database.get_user_location(user_id)
        lat = location["latitude"] if location else None
        lon = location["longitude"] if location else None

        notified = notifications.notify_all_emergency_contacts(
            user_id, lat, lon, checkin["risk_level"],
            f"User did not respond to a safety check-in within {CHECKIN_GRACE_MINUTES} minutes. "
            f"Reason: {checkin['reason']}"
        )

        database.log_sos_event(user_id, "auto_escalation_no_response", lat, lon, notified)
        database.mark_checkin_escalated(checkin["id"])

        print(f"Auto-escalated unresponsive check-in for user {user_id} — notified: {notified}")


def start_scheduler():
    scheduler = BackgroundScheduler()
    scheduler.add_job(check_for_silent_users, "interval", minutes=1)
    scheduler.start()
    return scheduler