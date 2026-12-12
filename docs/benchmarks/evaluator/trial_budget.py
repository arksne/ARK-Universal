"""Operator-only rehearsal. Synthetic events, no clock, dispatch or trials."""

TOKEN_LIMIT = 24_000
DURATION_MS = 20 * 60 * 1000


def _count(value, minimum=0):
    if type(value) is not int or value < minimum:
        raise ValueError("invalid count or timestamp")
    return value


class TrialBudget:
    """One synthetic attempt, with monotonic milliseconds from a common clock.

    Only a matching receipt can settle a reservation. A submitted result means
    budget eligibility, not source validation or a successful benchmark.
    """

    def __init__(self, delivered_ms, *, token_limit=TOKEN_LIMIT):
        self._last = _count(delivered_ms)
        self._deadline = self._last + DURATION_MS
        self._limit = _count(token_limit, 1)
        if self._limit > TOKEN_LIMIT:
            raise ValueError("rehearsal cannot raise the protocol limit")
        self.spent = 0
        self.status = "ready"
        self._turn = 0

    def reserve(self, now_ms, *, input_tokens, max_output_tokens):
        """Return a turn number or deny before dispatch, without charging.

        Recount the complete input on every turn, including prior messages,
        tool definitions and tool transcripts. Do not assume a cache discount.
        """
        if self.status != "ready":
            raise ValueError("attempt closed or turn already pending")
        self._last = _count(now_ms, self._last)
        self._input = _count(input_tokens, 1)
        self._cap = _count(max_output_tokens, 1)
        if now_ms >= self._deadline:
            self.status = "expired"
        elif self.spent + self._input + self._cap > self._limit:
            self.status = "denied"
        else:
            self._turn += 1
            self.status = "pending"
            return self._turn
        return None

    def reconcile(self, now_ms, turn, *, input_tokens=None, output_tokens=None,
                  cached_input_tokens=0, reasoning_tokens=0, result="incomplete"):
        """Settle actual usage once. Malformed or mismatched receipts end the attempt.

        The synthetic result is 'continue', 'incomplete' or 'source' (a final
        submission). Usage includes cache and reasoning subsets respectively.
        """
        if self.status != "pending":
            raise ValueError("no pending turn")
        self.status = "invalid"  # Never retry a missing or inconsistent receipt.
        if _count(turn, 1) != self._turn:
            raise ValueError("wrong turn")
        self._last = _count(now_ms, self._last)
        # Record known costs even when late or over the reservation.
        self.spent += _count(input_tokens) + _count(output_tokens)
        if (input_tokens != self._input or output_tokens > self._cap
                or _count(cached_input_tokens) > input_tokens
                or _count(reasoning_tokens) > output_tokens
                or type(result) is not str or result not in ("continue", "incomplete", "source")):
            raise ValueError("inconsistent receipt")

        if now_ms >= self._deadline:
            self.status = "expired"
        elif result == "incomplete" or output_tokens == reasoning_tokens:
            self.status = "incomplete"
        elif result == "source":
            self.status = "submitted"
        elif self.spent == self._limit:
            self.status = "exhausted"
        else:
            self.status = "ready"
