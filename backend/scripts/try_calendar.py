"""Try the calendar tools on a real, connected Google account, and tidy up afterwards.

Connect Google Calendar in the app first. Then, for that account's email:

    .venv/bin/python scripts/try_calendar.py you@example.com

It reads how many busy blocks the next 7 days have (never what they are), adds one test session
to the DewBetter calendar, moves it, and deletes it. The DewBetter calendar itself stays; the
app's "Disconnect" can remove it.
"""

import sys
from dataclasses import replace
from datetime import date, time, timedelta
from pathlib import Path

from sqlalchemy import select

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.calendar import tools  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.models import User  # noqa: E402
from app.models.choices import TimeOfDay  # noqa: E402


def main(email: str) -> None:
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email.lower()))
        if user is None:
            sys.exit("No DewBetter account with that email")
        today = date.today()
        busy = tools.busy_times(db, user, today, today + timedelta(days=6))
        print(f"1. read busy times: {len(busy)} busy blocks in the next 7 days")

        session = tools.RoutineSession(
            event_date=today + timedelta(days=1),
            time_of_day=TimeOfDay.PM,
            routine_name="DewBetter test",
            product_names=("Test product",),
        )
        event_id = tools.create_session(db, user, session)
        print("2. added a test session tomorrow evening")
        try:
            tools.update_session(db, user, event_id, replace(session, start_time=time(21, 0)))
            print("3. moved it to 21:00")
        finally:
            tools.delete_session(db, user, event_id)
            print("4. deleted it")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
