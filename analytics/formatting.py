def format_minutes(minutes) -> str:
    """75 -> '1h 15m', 120 -> '2h', 45 -> '45m', None/0 -> '0m'."""
    minutes = int(minutes or 0)
    hours, remainder = divmod(minutes, 60)
    if hours and remainder:
        return f"{hours}h {remainder:02d}m"
    if hours:
        return f"{hours}h"
    return f"{remainder}m"