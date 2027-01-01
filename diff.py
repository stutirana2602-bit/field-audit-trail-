from typing import Any, Mapping


def generate_field_diff(before: Mapping[str, Any], after: Mapping[str, Any]) -> dict:
    """Return changed top-level fields, distinguishing absent keys from null."""
    changes = {}
    for field in sorted(set(before) | set(after)):
        old_present, new_present = field in before, field in after
        old_value, new_value = before.get(field), after.get(field)
        if old_present != new_present or old_value != new_value:
            changes[field] = {
                "old": {"present": old_present, "value": old_value},
                "new": {"present": new_present, "value": new_value},
            }
    return changes
