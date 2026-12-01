"""Behavior checks for both unchanged and instrumented CPython executables."""

import gc
import random
import threading
import unittest


class ScanTests(unittest.TestCase):
    def test_random_value_and_slice_semantics(self):
        rng = random.Random(703)
        for _ in range(200):
            values = [rng.randrange(-3, 4) for _ in range(rng.randrange(70))]
            for kind in (list, tuple):
                data = kind(values)
                for value in range(-5, 6):
                    positions = [i for i, x in enumerate(values) if x == value]
                    self.assertEqual(value in data, bool(positions))
                    self.assertEqual(data.count(value), len(positions))
                    for start, stop in ((0, len(data)), (-100, 100), (-5, -1), (10, 3)):
                        lo, hi, _ = slice(start, stop).indices(len(data))
                        wanted = [i for i in positions if lo <= i < hi]
                        if wanted:
                            self.assertEqual(data.index(value, start, stop), wanted[0])
                        else:
                            with self.assertRaises(ValueError):
                                data.index(value, start, stop)

    def test_exceptions_preserved(self):
        class MarkerError(Exception):
            pass

        class Raises:
            def __eq__(self, other):
                raise MarkerError("sentinel")

        for kind in (list, tuple):
            for operation in ("contains", "index", "count"):
                data = kind([Raises()] * 2049)
                with self.assertRaisesRegex(MarkerError, "sentinel"):
                    if operation == "contains":
                        object() in data
                    else:
                        getattr(data, operation)(object())

    def test_reentrant_list_mutation(self):
        for operation in ("contains", "index", "count"):
            data, finalized = [], []

            class Clears:
                def __eq__(self, other):
                    data.clear()
                    gc.collect()
                    return False

                def __del__(self):
                    finalized.append(True)

            data.append(Clears())
            if operation == "contains":
                self.assertFalse(object() in data)
            elif operation == "count":
                self.assertEqual(data.count(object()), 0)
            else:
                with self.assertRaises(ValueError):
                    data.index(object())
            self.assertEqual(finalized, [True])

    def test_nested_calls_and_truth_conversion(self):
        class Result:
            def __bool__(self):
                self_check = (1,) * 2049
                assert self_check.count(1) == 2049
                return False

        class Reenters:
            def __eq__(self, other):
                assert 7 not in [1] * 2049
                return Result()

        for kind in (list, tuple):
            data = kind([Reenters()])
            self.assertFalse(object() in data)
            self.assertEqual(data.count(object()), 0)
            with self.assertRaises(ValueError):
                data.index(object())

    def test_identity_fast_path_across_poll_boundaries(self):
        sentinel = object()
        for kind in (list, tuple):
            data = kind([sentinel] * 4097)
            self.assertTrue(sentinel in data)
            self.assertEqual(data.count(sentinel), 4097)
            self.assertEqual(data.index(sentinel, 2049), 2049)

    def test_concurrent_resize(self):
        data, start, done, failures = [], threading.Event(), threading.Event(), []

        def resize():
            try:
                start.wait()
                for _ in range(3000):
                    data.extend([1] * 128)
                    data.clear()
            except BaseException as exc:
                failures.append(repr(exc))
            finally:
                done.set()

        worker = threading.Thread(target=resize)
        worker.start()
        start.set()
        for _ in range(3000):
            self.assertFalse(-1 in data)
            self.assertEqual(data.count(-1), 0)
            with self.assertRaises(ValueError):
                data.index(-1)
        worker.join(timeout=30)
        self.assertFalse(worker.is_alive())
        self.assertTrue(done.is_set())
        self.assertEqual(failures, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
