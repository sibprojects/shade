"""Fake answer provider and question detector for engine tests."""

import threading

from shade.models import Usage


class FakeProvider:
    """Each call to stream_answer consumes the next script entry.

    A script entry is a list of chunks; a chunk may be a threading.Event, which
    makes the stream wait for it (to simulate a slow stream), or an Exception,
    which is raised.
    """

    model = "fake-model"
    detector_model = "fake-model"

    def __init__(self, scripts, supports_images=True):
        self.scripts = list(scripts)
        self.supports_images = supports_images
        self.last_usage = Usage()
        self.user_texts = []

    def stream_answer(self, system, user_text, image_png, cancel):
        self.user_texts.append(user_text)
        script = self.scripts.pop(0)
        for item in script:
            if isinstance(item, threading.Event):
                item.wait(5)
                continue
            if isinstance(item, Exception):
                raise item
            yield item
            if cancel.is_set():
                return
        self.last_usage = Usage(100, 10)

    def detect(self, system, user_text):
        return "NONE"


class FakeDetector:
    def __init__(self, answer="How do you test it?"):
        self.answer = answer
        self.calls = 0

    def check(self, latest, recent):
        self.calls += 1
        return self.answer if latest.source == "them" else None
