"""按北京时间统计器材占用情况；只读取有效预约，不修改数据库。"""

from collections import defaultdict
from datetime import date, datetime, timedelta

from database import get_connection


TIME_FORMAT = "%Y-%m-%d %H:%M"


def _merged_minutes(intervals):
    """合并重叠区间，避免异常或重复数据造成占用率超过 100%。"""
    total = 0
    current_start = current_end = None
    for start, end in sorted(intervals):
        if current_end is None or start > current_end:
            if current_end is not None:
                total += int((current_end - current_start).total_seconds() // 60)
            current_start, current_end = start, end
        elif end > current_end:
            current_end = end
    if current_end is not None:
        total += int((current_end - current_start).total_seconds() // 60)
    return total


def usage_report(start_date: str, days: int = 7) -> dict:
    """返回每日占用率、类别占用率和热门器材，统计区间为左闭右开。"""
    if type(days) is not int or not 1 <= days <= 14:
        raise ValueError("统计天数应为 1 至 14。")
    try:
        first_day = date.fromisoformat(start_date)
        if first_day.isoformat() != start_date:
            raise ValueError
    except (TypeError, ValueError):
        raise ValueError("开始日期格式应为 YYYY-MM-DD。") from None

    period_start = datetime.combine(first_day, datetime.min.time())
    period_end = period_start + timedelta(days=days)
    with get_connection() as connection:
        equipment = [dict(row) for row in connection.execute(
            "SELECT id, name, category FROM equipment ORDER BY id"
        )]
        bookings = [dict(row) for row in connection.execute("""
            SELECT r.id AS reservation_id, i.equipment_id, r.start_time, r.end_time
            FROM reservations AS r
            JOIN reservation_items AS i ON i.reservation_id = r.id
            WHERE r.status = 'active' AND r.start_time < ? AND r.end_time > ?
        """, (period_end.strftime(TIME_FORMAT), period_start.strftime(TIME_FORMAT)))]

    by_item = defaultdict(list)
    reservation_ids = set()
    for booking in bookings:
        by_item[booking["equipment_id"]].append((
            datetime.strptime(booking["start_time"], TIME_FORMAT),
            datetime.strptime(booking["end_time"], TIME_FORMAT),
        ))
        reservation_ids.add(booking["reservation_id"])

    minutes_by_item = defaultdict(int)
    minutes_by_category = defaultdict(int)
    category_counts = defaultdict(int)
    for item in equipment:
        category_counts[item["category"]] += 1

    daily = []
    for offset in range(days):
        day_start = period_start + timedelta(days=offset)
        day_end = day_start + timedelta(days=1)
        used = 0
        busy_items = 0
        for item in equipment:
            clipped = [
                (max(start, day_start), min(end, day_end))
                for start, end in by_item[item["id"]]
                if start < day_end and end > day_start
            ]
            minutes = _merged_minutes(clipped)
            if minutes:
                busy_items += 1
                used += minutes
                minutes_by_item[item["id"]] += minutes
                minutes_by_category[item["category"]] += minutes
        capacity = len(equipment) * 1440
        daily.append({
            "date": day_start.date().isoformat(),
            "booked_hours": round(used / 60, 2),
            "utilization_percent": round(used * 100 / capacity, 2) if capacity else 0,
            "busy_equipment_count": busy_items,
        })

    categories = [{
        "category": category,
        "equipment_count": count,
        "booked_hours": round(minutes_by_category[category] / 60, 2),
        "utilization_percent": round(
            minutes_by_category[category] * 100 / (count * days * 1440), 2
        ),
    } for category, count in sorted(category_counts.items())]
    top_equipment = [{
        "id": item["id"],
        "name": item["name"],
        "booked_hours": round(minutes_by_item[item["id"]] / 60, 2),
    } for item in equipment if minutes_by_item[item["id"]]]
    top_equipment.sort(key=lambda item: (-item["booked_hours"], item["id"]))

    return {
        "start_date": first_day.isoformat(),
        "days": days,
        "equipment_count": len(equipment),
        "active_reservation_count": len(reservation_ids),
        "booked_hours": round(sum(row["booked_hours"] for row in daily), 2),
        "daily": daily,
        "categories": categories,
        "top_equipment": top_equipment[:5],
    }
