"""为多种器材寻找可同时借用的最近时段。

查询只读；真正预约仍由 booking_service 在事务中重新检查冲突。
"""

from datetime import datetime, timedelta

from database import get_connection


TIME_FORMAT = "%Y-%m-%d %H:%M"


def parse_requirements(text: str) -> list[dict]:
    """把“篮球*2, 足球*1”转换成器材需求。"""
    if not isinstance(text, str):
        raise ValueError("请填写器材需求，例如：篮球*2, 足球*1。")
    parts = [part.strip() for part in text.replace("，", ",").split(",")]
    if not parts or any(not part for part in parts):
        raise ValueError("需求格式应为：篮球*2, 足球*1。")
    requirements = []
    for part in parts:
        pieces = part.replace("×", "*").split("*")
        if len(pieces) != 2 or not pieces[0].strip() or not pieces[1].strip().isdigit():
            raise ValueError("每项需求应写成“器材关键词*数量”，例如：篮球*2。")
        requirements.append({"keyword": pieces[0].strip(), "quantity": int(pieces[1])})
    return requirements


def _assign(requirements, equipment, busy_ids):
    """二分图增广匹配：一件实物只分配给一个需求位置。"""
    slots = []
    for requirement in requirements:
        keyword = requirement["keyword"].casefold()
        choices = [
            item for item in equipment
            if keyword in " ".join(str(item[field]) for field in
                               ("id", "name", "category", "description")).casefold()
            and item["id"] not in busy_ids
        ]
        for _ in range(requirement["quantity"]):
            slots.append((requirement["keyword"], choices))

    owners = {}  # 器材编号 -> 需求位置

    def visit(slot_index, seen):
        for item in slots[slot_index][1]:
            equipment_id = item["id"]
            if equipment_id in seen:
                continue
            seen.add(equipment_id)
            previous = owners.get(equipment_id)
            if previous is None or visit(previous, seen):
                owners[equipment_id] = slot_index
                return True
        return False

    for slot_index in sorted(range(len(slots)), key=lambda index: len(slots[index][1])):
        if not visit(slot_index, set()):
            return None

    selected = [None] * len(slots)
    by_id = {item["id"]: item for item in equipment}
    for equipment_id, slot_index in owners.items():
        item = by_id[equipment_id]
        selected[slot_index] = {
            "id": equipment_id,
            "name": item["name"],
            "for_keyword": slots[slot_index][0],
        }
    return selected


def recommend_bundle(
    requirements: list[dict],
    start_time: str,
    end_time: str,
    search_days: int = 7,
    max_suggestions: int = 3,
) -> dict:
    """返回原时段及其后最近的多器材可行方案，不写数据库。"""
    if not isinstance(requirements, list) or not 1 <= len(requirements) <= 5:
        raise ValueError("请填写 1 至 5 种器材需求。")
    normalized = []
    for item in requirements:
        if not isinstance(item, dict):
            raise ValueError("每项需求需包含关键词和数量。")
        keyword, quantity = item.get("keyword"), item.get("quantity")
        if not isinstance(keyword, str) or not keyword.strip() or len(keyword) > 30:
            raise ValueError("器材关键词不能为空，且不能超过 30 字。")
        if type(quantity) is not int or not 1 <= quantity <= 10:
            raise ValueError("每种器材的数量应为 1 至 10。")
        normalized.append({"keyword": keyword.strip(), "quantity": quantity})
    if sum(item["quantity"] for item in normalized) > 20:
        raise ValueError("单次最多规划 20 件器材。")
    if type(search_days) is not int or not 1 <= search_days <= 14:
        raise ValueError("搜索范围应为 1 至 14 天。")
    if type(max_suggestions) is not int or not 1 <= max_suggestions <= 5:
        raise ValueError("方案数量应为 1 至 5。")

    try:
        start = datetime.strptime(start_time.strip(), TIME_FORMAT)
        end = datetime.strptime(end_time.strip(), TIME_FORMAT)
    except (AttributeError, ValueError):
        raise ValueError("时间格式应为 YYYY-MM-DD HH:MM。") from None
    if start >= end:
        raise ValueError("结束时间必须晚于开始时间。")
    duration = end - start
    if duration > timedelta(days=1):
        raise ValueError("单次借用时长不能超过 24 小时。")

    horizon = start + timedelta(days=search_days)
    with get_connection() as connection:
        equipment = [dict(row) for row in connection.execute(
            "SELECT id, name, category, description FROM equipment ORDER BY id"
        )]
        bookings = [dict(row) for row in connection.execute("""
            SELECT i.equipment_id, r.start_time, r.end_time
            FROM reservations AS r
            JOIN reservation_items AS i ON i.reservation_id = r.id
            WHERE r.status = 'active' AND r.end_time > ? AND r.start_time < ?
        """, (start.strftime(TIME_FORMAT), (horizon + duration).strftime(TIME_FORMAT)))]

    if _assign(normalized, equipment, set()) is None:
        return {
            "requested_time_available": False,
            "inventory_sufficient": False,
            "suggestions": [],
            "message": "现有器材数量不足，无法组成所需组合。",
        }

    # 可用性只会在预约结束时增加；另加每天同一时间供人选择。
    candidates = {start}
    candidates.update(start + timedelta(days=day) for day in range(1, search_days + 1))
    for booking in bookings:
        free_at = datetime.strptime(booking["end_time"], TIME_FORMAT)
        if start <= free_at <= horizon:
            candidates.add(free_at)

    suggestions = []
    requested_time_available = False
    for candidate in sorted(candidates):
        candidate_end = candidate + duration
        busy_ids = {
            booking["equipment_id"] for booking in bookings
            if booking["start_time"] < candidate_end.strftime(TIME_FORMAT)
            and booking["end_time"] > candidate.strftime(TIME_FORMAT)
        }
        selected = _assign(normalized, equipment, busy_ids)
        if candidate == start:
            requested_time_available = selected is not None
        if selected is None:
            continue
        suggestions.append({
            "start_time": candidate.strftime(TIME_FORMAT),
            "end_time": candidate_end.strftime(TIME_FORMAT),
            "delay_minutes": int((candidate - start).total_seconds() // 60),
            "equipment_ids": [item["id"] for item in selected],
            "equipment": selected,
        })
        if len(suggestions) >= max_suggestions:
            break

    return {
        "requested_time_available": requested_time_available,
        "inventory_sufficient": True,
        "suggestions": suggestions,
        "message": ("原时段可借。" if requested_time_available else
                    "原时段有冲突，已搜索最近的可行组合。" if suggestions else
                    "搜索范围内没有可行时段。"),
    }
