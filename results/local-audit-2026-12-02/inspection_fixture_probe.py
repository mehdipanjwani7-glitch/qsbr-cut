"""Private scheduling probe; neither a runtime change nor an upstream test.

Inspect a thread in this process without requesting child-process debugging
privileges. Pause at a real opcode position after the fixture's sendall and
before its sleep call. This is one legal schedule, made deterministic.
"""

import hashlib
import json
import os
from pathlib import Path
import socket
import sys
import threading

from _remote_debugging import RemoteUnwinder


ORIGINAL = """\
import time, sys, socket

sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
sock.connect(('localhost', {port}))

def foo():
    sock.sendall(b"ready")
    time.sleep(10_000)

foo()
"""

STABLE_CALLER = """\
import time, sys, socket

sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
sock.connect(('localhost', {port}))

def bar():
    sock.sendall(b"ready")
    time.sleep(10_000)

def foo():
    bar()

foo()
"""


class SamplingComplete(BaseException):
    pass


def observe(template, label):
    reached = threading.Event()
    release = threading.Event()
    errors = []
    namespace = {}
    filename = f"qsbr-audit-{label}.py"
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("localhost", 0))
    listener.listen(1)
    listener.settimeout(5)
    source = template.format(port=listener.getsockname()[1])
    compiled = compile(source, filename, "exec")

    def trace(frame, event, arg):
        if frame.f_code.co_filename != filename:
            return None
        if event == "line" and frame.f_code.co_firstlineno == 6 and frame.f_lineno == 8:
            reached.set()
            if not release.wait(10):
                raise RuntimeError("Sampler did not release target")
            # Do not enter the fixture's deliberately long sleep.
            raise SamplingComplete
        return trace

    def run_target():
        sys.settrace(trace)
        try:
            exec(compiled, namespace)
        except SamplingComplete:
            pass
        except BaseException as error:
            errors.append(repr(error))
        finally:
            sys.settrace(None)
            if "sock" in namespace:
                namespace["sock"].close()

    worker = threading.Thread(target=run_target, daemon=True)
    connection = None
    try:
        worker.start()
        connection, _ = listener.accept()
        connection.settimeout(5)
        assert connection.recv(5) == b"ready"
        assert reached.wait(5), errors
        unwinder = RemoteUnwinder(os.getpid(), opcodes=True, all_threads=True)
        frames = [
            frame
            for interpreter in unwinder.get_stack_trace()
            for thread in interpreter.threads
            for frame in thread.frame_info
            if frame.filename == filename and frame.funcname == "foo"
        ]
        assert len(frames) == 1, frames
        location = frames[0].location
        actual = tuple(location)
        return {"variant": label, "location": actual}
    finally:
        release.set()
        worker.join(5)
        listener.close()
        if connection is not None:
            connection.close()
        assert not worker.is_alive(), "Target thread did not finish"
        assert not errors, errors


if __name__ == "__main__":
    results = [observe(ORIGINAL, "original"), observe(STABLE_CALLER, "stable-caller")]
    assert tuple(results[0]["location"]) == (8, 8, 4, 8), results
    assert tuple(results[0]["location"]) not in ((7, 7, 4, 26), (8, 8, 4, 22))
    assert tuple(results[1]["location"]) == (11, 11, 4, 9), results
    print(json.dumps({
        "executable": sys.executable,
        "executable_sha256": hashlib.sha256(Path(sys.executable).read_bytes()).hexdigest(),
        "version": sys.version,
        "results": results,
        "old_assertion": "fails under this legal schedule",
        "stable_caller_assertion": "passes exact equality",
        "scope": "self-process scheduling probe; not an MSan run or full upstream test",
    }, indent=2))
