"""Behavior checks for both unchanged and instrumented CPython executables."""

import gc
import random
import threading
import unittest


class ScanTests(unittest.TestCase):
    def test_values_and_bounds_across_reporting_boundaries(self):
        for size in (0, 1, 1022, 1023, 1024, 1025, 2047, 2048, 2049, 4097):
            for kind in (list, tuple):
                for position in sorted({0, max(0, size - 1), min(1023, size)}):
                    values = [1] * size
                    if position < size:
                        values[position] = False
                    data = kind(values)
                    expected = int(position < size)
                    with self.subTest(kind=kind.__name__, size=size, position=position):
                        self.assertEqual(False in data, bool(expected))
                        self.assertEqual(data.count(False), expected)
                        if expected:
                            self.assertEqual(data.index(False), position)
                        else:
                            with self.assertRaises(ValueError):
                                data.index(False)
                        for start, stop in ((1022, 1026), (1023, 2049), (-2049, -1), (2048, 1023)):
                            lo, hi, _ = slice(start, stop).indices(size)
                            if expected and lo <= position < hi:
                                self.assertEqual(data.index(False, start, stop), position)
                            else:
                                with self.assertRaises(ValueError):
                                    data.index(False, start, stop)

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

    def test_mutation_and_finalization_at_reporting_boundaries(self):
        for position in (1022, 1023, 1024, 2047, 2048):
            for operation in ("contains", "index", "count"):
                data, finalized, comparisons = [], [], []

                class Clears:
                    def __eq__(self, other):
                        comparisons.append(True)
                        data.clear()
                        gc.collect()
                        return False

                    def __del__(self):
                        finalized.append(True)

                data.extend([1] * position + [Clears()] + [1] * 4097)
                with self.subTest(position=position, operation=operation):
                    if operation == "contains":
                        self.assertFalse(object() in data)
                    elif operation == "count":
                        self.assertEqual(data.count(object()), 0)
                    else:
                        with self.assertRaises(ValueError):
                            data.index(object())
                    self.assertEqual(comparisons, [True])
                    self.assertEqual(finalized, [True])
                    self.assertEqual(data, [])

    def test_exception_after_crossing_reporting_boundary(self):
        class ScanError(Exception):
            pass

        class Raises:
            def __eq__(self, other):
                raise ScanError("after checkpoint")

        for kind in (list, tuple):
            for position in (1023, 1024, 2048):
                for operation in ("contains", "index", "count"):
                    data = kind([1] * position + [Raises()] + [1] * 4097)
                    with self.subTest(kind=kind.__name__, position=position, operation=operation):
                        with self.assertRaisesRegex(ScanError, "after checkpoint"):
                            if operation == "contains":
                                object() in data
                            else:
                                getattr(data, operation)(object())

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
        # Every array is larger than the reporting interval. The old 128-item
        # arrays did not exercise a report during a concurrent native scan.
        data, start, done, failures = [1] * 4097, threading.Event(), threading.Event(), []

        def resize():
            try:
                if not start.wait(timeout=30):
                    raise TimeoutError("Scanner did not start")
                for _ in range(500):
                    for size in (4097, 8193, 16385):
                        data[:] = [1] * size
            except BaseException as exc:
                failures.append(repr(exc))
            finally:
                done.set()

        worker = threading.Thread(target=resize)
        worker.start()
        start.set()
        for _ in range(300):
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
