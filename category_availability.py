"""按关键词统计指定时段可借的实物器材数量。"""

from datetime import datetime

from database import get_connection


TIME_FORMAT = "%Y-%m-%d %H:%M"


def category_availability(keyword: str, start_time: str, end_time: str) -> dict:
    """返回匹配器材的总数、占用数、剩余数和具体编号；只读。"""
    if not isinstance(keyword, str) or not keyword.strip():
        raise ValueError("请输入器材关键词，例如篮球或足球。")
    if not isinstance(start_time, str) or not isinstance(end_time, str):
        raise ValueError("时间格式应为 YYYY-MM-DD HH:MM。")
    try:
        start = datetime.strptime(start_time.strip(), TIME_FORMAT)
        end = datetime.strptime(end_time.strip(), TIME_FORMAT)
    except ValueError:
        raise ValueError("时间格式应为 YYYY-MM-DD HH:MM。") from None
    if start >= end:
        raise ValueError("结束时间必须晚于开始时间。")

    start_text = start.strftime(TIME_FORMAT)
    end_text = end.strftime(TIME_FORMAT)
    needle = keyword.strip().casefold()
    with get_connection() as connection:
        equipment = [dict(row) for row in connection.execute(
            "SELECT id, name, category FROM equipment ORDER BY id"
        )]
        matched = [item for item in equipment if needle in (
            item["id"] + " " + item["name"] + " " + item["category"]
        ).casefold()]
        if not matched:
            raise ValueError(f"没有找到与“{keyword.strip()}”匹配的器材。")
        busy_ids = {row["equipment_id"] for row in connection.execute("""
            SELECT DISTINCT i.equipment_id
            FROM reservation_items AS i
            JOIN reservations AS r ON r.id = i.reservation_id
            WHERE r.status = 'active'
              AND r.start_time < ?
              AND r.end_time > ?
        """, (end_text, start_text))}

    available = [item for item in matched if item["id"] not in busy_ids]
    busy = [item for item in matched if item["id"] in busy_ids]
    return {
        "keyword": keyword.strip(),
        "start_time": start_text,
        "end_time": end_text,
        "total_count": len(matched),
        "busy_count": len(busy),
        "available_count": len(available),
        "available_equipment": available,
        "busy_equipment": busy,
    }
