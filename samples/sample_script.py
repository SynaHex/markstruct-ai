"""Sample Python module for MarkStruct AI conversion testing."""


def normalize_score(passed: int, total: int) -> float:
    """Return a percentage score between 0 and 100."""
    if total <= 0:
        return 0.0
    return round((passed / total) * 100.0, 2)
