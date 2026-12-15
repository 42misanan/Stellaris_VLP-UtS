"""Check the MOD's event entry points without launching Stellaris."""

from pathlib import Path
import re
import sys


# id -> (event scope, on_action, dispatch list)
ENTRY_POINTS = {
    "VRPUtS_event.400": ("country_event", "on_monthly_pulse_country", "events"),
    "VRPUtS_event.699": ("country_event", "on_monthly_pulse_country", "events"),
    "VRPUtS_event.500": ("planet_event", "on_colony_5_year_pulse", "random_events"),
    "VRPUtS_event.600": ("planet_event", "on_colony_5_year_pulse", "random_events"),
    "VRPUtS_event.701": ("ship_event", "on_entering_system_first_time", "events"),
}
TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|#[^\r\n]*|[{}=]|[^\s"{}=#]+')


def blocks(tokens):
    """Group braces; keep quoted text intact and ignore comments."""
    stack = [[]]
    for token in tokens:
        if token == "{":
            child = []
            stack[-1].append(child)
            stack.append(child)
        elif token == "}":
            if len(stack) == 1:
                raise ValueError("unmatched closing brace")
            stack.pop()
        else:
            stack[-1].append(token)
    if len(stack) != 1:
        raise ValueError("unclosed brace")
    return stack[0]


def assignments(nodes):
    for key, equals, value in zip(nodes, nodes[1:], nodes[2:]):
        if isinstance(key, str) and equals == "=":
            yield key.strip('"'), value


def check(root):
    errors = []
    definitions = {name: [] for name in ENTRY_POINTS}
    registrations = {name: [] for name in ENTRY_POINTS}
    for directory in ("common", "events"):
        for path in sorted((root / directory).rglob("*")):
            if not path.is_file() or path.suffix not in ("", ".txt"):
                continue
            relative = path.relative_to(root)
            tokens = [
                token
                for token in TOKEN.findall(path.read_text(encoding="utf-8-sig"))
                if not token.startswith("#")
            ]
            if any(
                key.strip('"').lower() == "mean_time_to_happen" and equals == "="
                for key, equals in zip(tokens, tokens[1:])
            ):
                errors.append(f"{relative}: mean_time_to_happen is not allowed")

            # Extensionless files are checked for MTTH, but not counted as loaded callbacks.
            if path.suffix != ".txt":
                continue
            if directory != "events" and relative.parts[1] != "on_actions":
                continue
            try:
                bodies = blocks(tokens)
            except ValueError as error:
                errors.append(f"{relative}: {error}")
                continue
            for key, body in assignments(bodies):
                if not isinstance(body, list):
                    continue
                if directory == "events":
                    fields = dict(assignments(body))
                    event_id = fields.get("id", "")
                    if isinstance(event_id, str) and event_id.strip('"') in definitions:
                        definitions[event_id.strip('"')].append(
                            (key, fields.get("is_triggered_only"))
                        )
                else:
                    for dispatch, entries in assignments(body):
                        if dispatch not in ("events", "random_events") or not isinstance(entries, list):
                            continue
                        ids = entries if dispatch == "events" else (
                            value for _, value in assignments(entries)
                        )
                        for event_id in ids:
                            if isinstance(event_id, str) and event_id.strip('"') in registrations:
                                registrations[event_id.strip('"')].append((key, dispatch))

    for event_id, (scope, hook, dispatch) in ENTRY_POINTS.items():
        if definitions[event_id] != [(scope, "yes")]:
            errors.append(f"{event_id}: expected one triggered-only {scope}; found {definitions[event_id]}")
        if registrations[event_id] != [(hook, dispatch)]:
            errors.append(f"{event_id}: expected one {hook}/{dispatch} registration; found {registrations[event_id]}")
    return errors


if __name__ == "__main__":
    errors = check(Path(__file__).resolve().parents[1])
    if errors:
        sys.exit("\n".join(errors))
    print("PASS: no MTTH; five event entry points remain registered once.")
