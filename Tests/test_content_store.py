"""Independent content-store invariants, not historical fixtures."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import unittest
from Core.content_store import ContentKey, ContentMismatch, ContentStore, fingerprint, same_bytes


class ContentStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.store = ContentStore(self.root / "objects")

    def make(self, name, data):
        p = self.root / name
        p.write_bytes(data)
        return p

    def blobs(self):
        return list(self.store.root.rglob("*.blob"))

    def test_repeat_ingestion(self):
        p = self.make("one.md", b"same")
        self.assertEqual(self.store.put(p), self.store.put(p))
        self.assertEqual(len(self.blobs()), 1)

    def test_different_names_same_bytes(self):
        a, b = self.make("a.md", b"same"), self.make("b.json", b"same")
        self.assertEqual(self.store.put(a), self.store.put(b))
        self.assertEqual(len(self.blobs()), 1)
        self.assertTrue(a.exists() and b.exists())

    def test_equal_sizes_not_equal_content(self):
        a, b = self.make("a", b"one"), self.make("b", b"two")
        self.assertNotEqual(self.store.put(a), self.store.put(b))
        self.assertEqual(len(self.blobs()), 2)

    def test_empty_content(self):
        a, b = self.make("a", b""), self.make("b", b"")
        self.assertEqual(self.store.put(a), self.store.put(b))
        self.assertEqual(len(self.blobs()), 1)

    def test_binary_and_line_endings_are_preserved(self):
        a = self.make("a", b"\x00\xff\r\n")
        b = self.make("b", b"\x00\xff\n")
        self.assertNotEqual(self.store.put(a), self.store.put(b))
        self.assertEqual(self.store.verify(self.store.put(a)).read_bytes(), a.read_bytes())

    def test_corrupt_existing_object_never_overwritten(self):
        p = self.make("a", b"good")
        key = self.store.put(p)
        dest = self.store.path_for(key)
        dest.write_bytes(b"evil")
        with self.assertRaises(ContentMismatch):
            self.store.put(p)
        self.assertEqual(dest.read_bytes(), b"evil")
        self.assertEqual(p.read_bytes(), b"good")

    def test_concurrent_writers(self):
        sources = [self.make(f"source{i}", b"shared" * 1000) for i in range(12)]
        with ThreadPoolExecutor(max_workers=8) as pool:
            keys = list(pool.map(self.store.put, sources))
        self.assertEqual(len(set(keys)), 1)
        self.assertEqual(len(self.blobs()), 1)
        self.assertFalse(list(self.store.root.rglob(".pending-*")))

    @unittest.skipUnless(__import__('os').name == 'nt', 'Windows sharing semantics')
    def test_exclusive_destination_handle_preserves_verified_object(self):
        # Controlled sharing conflict, not attribution of a production error.
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        acquire = kernel.CreateFileW
        acquire.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                            ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD,
                            wintypes.HANDLE]
        acquire.restype = wintypes.HANDLE
        release = kernel.CloseHandle
        release.argtypes = [wintypes.HANDLE]
        release.restype = wintypes.BOOL
        source = self.make('sharing-source', b'immutable')
        key = self.store.put(source)
        target = self.store.path_for(key)
        # GENERIC_READ, no sharing, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL.
        handle = acquire(str(target), 0x80000000, 0, None, 3, 0x80, None)
        if handle == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            with self.assertRaises(PermissionError):
                self.store.put(source)
        finally:
            if not release(handle):
                raise ctypes.WinError(ctypes.get_last_error())
        # Verify again only after a known state change: our own handle closed.
        self.assertEqual(self.store.put(source), key)
        self.assertTrue(same_bytes(source, self.store.verify(key)))
        self.assertEqual(len(self.blobs()), 1)
        self.assertFalse(list(self.store.root.rglob('.pending-*')))

    def test_restore_exact_bytes(self):
        p = self.make("a", b"historical\x00data")
        key = self.store.put(p)
        restored = self.store.restore(key, self.root / "restored")
        self.assertTrue(same_bytes(p, restored))

    def test_restore_refuses_overwrite(self):
        p = self.make("a", b"source")
        q = self.make("existing", b"preserve")
        with self.assertRaises(FileExistsError):
            self.store.restore(self.store.put(p), q)
        self.assertEqual(q.read_bytes(), b"preserve")

    def test_invalid_key(self):
        with self.assertRaises(ValueError):
            ContentKey("../" + "a" * 61, 0)

    def test_nonregular_source(self):
        with self.assertRaises(ValueError):
            fingerprint(self.root)


if __name__ == "__main__":
    unittest.main()
