"""Numbers for records that live inside a header store. In a shared drawing every copy counts in its own range of SPAN numbers,
and the store's own counter `next` is always kept inside that range (`team.shared.seat_header`)."""

SPAN = 100000


def base_of(store: dict) -> int:
    n = store.get("next")
    return n // SPAN * SPAN if type(n) is int and n > 0 else 0


def free(prefix: str, taken, base: int = 0) -> str:
    n = base + 1 if base else len(taken) + 1
    while "%s%d" % (prefix, n) in taken:
        n += 1
    return "%s%d" % (prefix, n)
