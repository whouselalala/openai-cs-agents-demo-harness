from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.db import Database
from app.models import Booking, Flight


def seed_domain_data(database: Database) -> None:
    """Create deterministic demo data used by both tests and the local UI."""

    now = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    flights = [
        Flight(
            flight_number="FLT-123",
            origin="San Francisco",
            destination="Seattle",
            departure_at=now + timedelta(hours=4),
            arrival_at=now + timedelta(hours=6),
            status="on_time",
            delay_minutes=0,
            gate="A10",
            seats_available=18,
        ),
        Flight(
            flight_number="PA441",
            origin="Paris",
            destination="New York",
            departure_at=now - timedelta(hours=1),
            arrival_at=now + timedelta(hours=12),
            status="delayed",
            delay_minutes=300,
            gate="C22",
            seats_available=0,
        ),
        Flight(
            flight_number="NY802",
            origin="New York",
            destination="Austin",
            departure_at=now + timedelta(hours=8),
            arrival_at=now + timedelta(hours=12),
            status="scheduled",
            delay_minutes=0,
            gate="B5",
            seats_available=4,
        ),
        Flight(
            flight_number="NY950",
            origin="New York",
            destination="Austin",
            departure_at=now + timedelta(hours=18),
            arrival_at=now + timedelta(hours=22),
            status="scheduled",
            delay_minutes=0,
            gate="B12",
            seats_available=22,
        ),
        Flight(
            flight_number="NY982",
            origin="New York",
            destination="Austin",
            departure_at=now + timedelta(hours=22),
            arrival_at=now + timedelta(hours=27),
            status="scheduled",
            delay_minutes=0,
            gate="D7",
            seats_available=31,
        ),
    ]

    bookings = [
        Booking(
            confirmation_number="LL0EZ6",
            passenger_name="Demo Passenger",
            itinerary_json=json.dumps(["FLT-123"]),
            seat_assignments_json=json.dumps({"FLT-123": "12A"}),
            status="active",
        ),
        Booking(
            confirmation_number="IRROPS1",
            passenger_name="Delayed Passenger",
            itinerary_json=json.dumps(["PA441", "NY802"]),
            seat_assignments_json=json.dumps({"PA441": "18C", "NY802": "22B"}),
            status="active",
        ),
    ]

    with database.session() as session:
        if session.scalar(select(Flight.flight_number).limit(1)) is None:
            session.add_all(flights)
        if session.scalar(select(Booking.confirmation_number).limit(1)) is None:
            session.add_all(bookings)
