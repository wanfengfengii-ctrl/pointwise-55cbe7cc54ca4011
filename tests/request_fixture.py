from copy import deepcopy


class DeferredPost:
    """Hold an actual request until the caller releases it."""

    def __init__(self, client, path, payload):
        self.client = client
        self.path = path
        self.payload = deepcopy(payload)
        self.sent = False

    def release(self):
        if self.sent:
            raise RuntimeError('request has already been sent')
        self.sent = True
        return self.client.post(self.path, self.payload)
