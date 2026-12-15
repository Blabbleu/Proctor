"""Minimal non-network HTTP fixture for stdlib-only offline test environments."""
import json as json_module


class Request:
    def __init__(self, method, url):
        self.method, self.url = method, url


class Response:
    def __init__(self, status_code, *, content=None, json=None, request=None, headers=None):
        self.status_code, self.request = status_code, request
        self.headers = {k.lower(): v for k, v in (headers or {}).items()}
        self.content = (json_module.dumps(json).encode() if json is not None else
                        content.encode() if isinstance(content, str) else content)

    def raise_for_status(self):
        if not 200 <= self.status_code < 400:
            raise RuntimeError('synthetic HTTP error')


class Client:
    def __init__(self, **kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def get(self, *args, **kwargs):
        raise AssertionError('network forbidden')
