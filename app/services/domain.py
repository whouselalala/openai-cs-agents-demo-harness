from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import select

from app.db import Database
from app.models import Booking, CompensationCase, Flight


class DomainError(RuntimeError):
    pass


class TransientToolError(DomainError):
    pass


def _flight_dict(flight: Flight) -> dict[str, Any]:
    return {
        "flight_number": flight.flight_number,
        "origin": flight.origin,
        "destination": flight.destination,
        "departure_at": flight.departure_at.isoformat(),
        "arrival_at": flight.arrival_at.isoformat(),
        "status": flight.status,
        "delay_minutes": flight.delay_minutes,
        "gate": flight.gate,
        "seats_available": flight.seats_available,
    }


def _booking_dict(booking: Booking) -> dict[str, Any]:
    return {
        "confirmation_number": booking.confirmation_number,
        "passenger_name": booking.passenger_name,
        "itinerary": json.loads(booking.itinerary_json),
        "seat_assignments": json.loads(booking.seat_assignments_json),
        "status": booking.status,
    }


class DomainService:
    """Local airline service implementation.

    The public methods form the same boundary that can later be replaced by MCP
    clients without changing the Harness runtime.
    """

    POLICIES = {
        "rebooking": "因航空公司延误导致错过转机时，可在有余座的情况下免费改签到最早可行航班。",
        "compensation": "演示政策：延误达到 3 小时可申请酒店、餐食与合理地面交通支持。",
        "seat": "座位调整取决于余座；医疗相关前排需求需明确确认后执行。",
        "baggage": "随身行李与托运行李规则以票价和航线为准；行李异常应创建独立服务记录。",
        "cancellation": "取消订单属于不可逆写操作，必须在执行前获得明确审批。",
    }

    def __init__(self, database: Database) -> None:
        self.database = database

    async def get_booking(self, confirmation_number: str) -> dict[str, Any] | None:
        await asyncio.sleep(0)
        with self.database.session() as session:
            booking = session.get(Booking, confirmation_number)
            return _booking_dict(booking) if booking else None

    async def get_flight(self, flight_number: str) -> dict[str, Any] | None:
        await asyncio.sleep(0)
        with self.database.session() as session:
            flight = session.get(Flight, flight_number)
            return _flight_dict(flight) if flight else None

    async def get_itinerary_flights(self, confirmation_number: str) -> list[dict[str, Any]]:
        booking = await self.get_booking(confirmation_number)
        if not booking:
            return []
        results: list[dict[str, Any]] = []
        for number in booking["itinerary"]:
            flight = await self.get_flight(number)
            if flight:
                results.append(flight)
        return results

    async def search_alternatives(self, origin: str, destination: str) -> list[dict[str, Any]]:
        await asyncio.sleep(0)
        with self.database.session() as session:
            flights = session.scalars(
                select(Flight)
                .where(Flight.origin == origin, Flight.destination == destination)
                .order_by(Flight.departure_at.asc())
            ).all()
            return [_flight_dict(item) for item in flights if item.status != "cancelled"]

    async def get_policies(self, intents: tuple[str, ...]) -> dict[str, str]:
        await asyncio.sleep(0)
        topics: set[str] = set()
        if "rebook" in intents or "disruption" in intents:
            topics.add("rebooking")
        if "cancel" in intents:
            topics.add("cancellation")
        if "compensation" in intents or "disruption" in intents:
            topics.add("compensation")
        if "seat" in intents:
            topics.add("seat")
        if "baggage" in intents:
            topics.add("baggage")
        if not topics:
            topics.add("rebooking")
        return {topic: self.POLICIES[topic] for topic in sorted(topics)}

    async def rebook_flight(self, confirmation_number: str, new_flight_number: str) -> dict[str, Any]:
        await asyncio.sleep(0)
        with self.database.session() as session:
            booking = session.get(Booking, confirmation_number)
            flight = session.get(Flight, new_flight_number)
            if booking is None:
                raise DomainError("订单不存在。")
            if booking.status != "active":
                raise DomainError("当前订单状态不允许改签。")
            if flight is None or flight.seats_available <= 0:
                raise DomainError("目标航班不存在或无余座。")

            itinerary = json.loads(booking.itinerary_json)
            old_last = itinerary[-1] if itinerary else None
            if old_last == new_flight_number:
                return {"success": True, "idempotent": True, "booking": _booking_dict(booking)}
            if itinerary:
                itinerary[-1] = new_flight_number
            else:
                itinerary = [new_flight_number]
            seats = json.loads(booking.seat_assignments_json)
            if old_last:
                seats.pop(old_last, None)
            seats[new_flight_number] = "24C"
            booking.itinerary_json = json.dumps(itinerary)
            booking.seat_assignments_json = json.dumps(seats)
            flight.seats_available -= 1
            session.flush()
            return {"success": True, "booking": _booking_dict(booking)}

    async def cancel_booking(self, confirmation_number: str) -> dict[str, Any]:
        await asyncio.sleep(0)
        with self.database.session() as session:
            booking = session.get(Booking, confirmation_number)
            if booking is None:
                raise DomainError("订单不存在。")
            if booking.status == "cancelled":
                return {"success": True, "idempotent": True, "booking": _booking_dict(booking)}
            booking.status = "cancelled"
            session.flush()
            return {"success": True, "booking": _booking_dict(booking)}

    async def assign_seat(self, confirmation_number: str, flight_number: str, seat: str) -> dict[str, Any]:
        await asyncio.sleep(0)
        with self.database.session() as session:
            booking = session.get(Booking, confirmation_number)
            if booking is None:
                raise DomainError("订单不存在。")
            if booking.status != "active":
                raise DomainError("当前订单状态不允许调整座位。")
            itinerary = json.loads(booking.itinerary_json)
            if flight_number not in itinerary:
                raise DomainError("目标航班不在当前订单行程中。")
            seats = json.loads(booking.seat_assignments_json)
            seats[flight_number] = seat.upper()
            booking.seat_assignments_json = json.dumps(seats)
            session.flush()
            return {"success": True, "booking": _booking_dict(booking)}

    async def issue_compensation(
        self, confirmation_number: str, plan: dict[str, Any], operation_id: str
    ) -> dict[str, Any]:
        await asyncio.sleep(0)
        with self.database.session() as session:
            booking = session.get(Booking, confirmation_number)
            if booking is None:
                raise DomainError("订单不存在。")
            existing = session.scalar(
                select(CompensationCase).where(CompensationCase.operation_id == operation_id)
            )
            if existing is not None:
                return {
                    "success": True,
                    "idempotent": True,
                    "case_id": existing.id,
                    "confirmation_number": confirmation_number,
                    "plan": json.loads(existing.details_json),
                }
            case = CompensationCase(
                id=f"case_{uuid4().hex}",
                confirmation_number=confirmation_number,
                operation_id=operation_id,
                compensation_type="disruption_support",
                details_json=json.dumps(plan, ensure_ascii=False),
                status="issued",
            )
            session.add(case)
            session.flush()
            return {
                "success": True,
                "case_id": case.id,
                "confirmation_number": confirmation_number,
                "plan": plan,
            }

    async def health(self) -> dict[str, str]:
        await asyncio.sleep(0)
        with self.database.session() as session:
            session.execute(select(Flight.flight_number).limit(1))
        return {"database": "ok", "timestamp": datetime.now(timezone.utc).isoformat()}
