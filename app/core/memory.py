"""Chat history in RAM only; a user's chat starts fresh after `ttl` seconds idle or on New chat."""
import time


class Chats:
    def __init__(self, ttl=7200, clock=time.monotonic):
        self.ttl, self.clock, self._chats = ttl, clock, {}

    def get(self, user):
        seen, msgs = self._chats.get(user, (None, []))
        if seen is None or self.clock() - seen > self.ttl:
            self._chats.pop(user, None)
            return []
        return list(msgs)

    def add(self, user, role, text):
        msgs = self.get(user)
        msgs.append({"role": role, "text": text})
        self._chats[user] = (self.clock(), msgs[-40:])

    def new(self, user):
        self._chats.pop(user, None)
