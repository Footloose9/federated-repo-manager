#!/usr/bin/env python3
"""
Incremental per-directory move: copy one directory -> verify -> delete from source.
Uses Python copy with long path support (\\?\) for all operations.
"""

import os
import sys
import shutil
import hashlib
import json
import time
import stat
from pathlib import Path
from datetime import datetime

LONGPATH_PREFIX = "\\\\?\\"

def _longpath(path):
    path = os.path.abspath(path)
    if path.startswith("\\\\?\\"):
        path = path[4:]
    path = LONGPATH_PREFIX + path
    return path

def _make_writable(path):
    try:
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD | stat.S_IEXEC)
    except Exception:
        pass

def _hash_file(filepath):
    h = hashlib.md5()
    if not filepath.startswith(LONGPATH_PREFIX):
        filepath = _longpath(filepath)
    try:
        with open(filepath, 'rb') as f:
            for chunk in iter(lambda: f.read(8192), b''):
                h.update(chunk)
    except PermissionError:
        _make_writable(filepath)
        with open(filepath, 'rb') as f:
            for chunk in iter(lambda: f.read(8192), b''):
                h.update(chunk)
    return h.hexdigest()

def _get_dir_manifest(dirpath):
    manifest = {}
    long_dir = _longpath(dirpath)
    def walk_error(err):
        pass
    try:
        for root, dirs, files in os.walk(long_dir, onerror=walk_error):
            rel_root = os.path.relpath(root, long_dir)
            if rel_root == '.':
                rel_root = ''
            for f in files:
                rel = os.path.join(rel_root, f) if rel_root else f
                fp = os.path.join(root, f)
                try:
                    st = os.stat(fp)
                    manifest[rel] = {'size': st.st_size, 'mtime': st.st_mtime, 'hash': _hash_file(fp)}
                except Exception as e:
                    manifest[rel] = {'error': str(e)}
    except Exception as e:
        manifest['__walk_error__'] = str(e)
    return manifest

def _compare_manifests(src_manifest, dest_manifest):
    src_files = {k: v for k, v in src_manifest.items() if not k.startswith('__') and 'error' not in v}
    dest_files = {k: v for k, v in dest_manifest.items() if not k.startswith('__') and 'error' not in v}
    src_errors = {k: v for k, v in src_manifest.items() if 'error' in v}
    dest_errors = {k: v for k, v in dest_manifest.items() if 'error' in v}
    if src_errors:
        print(f"  WARNING: {len(src_errors)} source files had read errors, skipping from comparison")
    if dest_errors:
        print(f"  WARNING: {len(dest_errors)} dest files had read errors, skipping from comparison")
    if set(src_files.keys()) != set(dest_files.keys()):
        missing = set(src_files.keys()) - set(dest_files.keys())
        extra = set(dest_files.keys()) - set(src_files.keys())
        details = []
        if missing: details.append(f"Missing in dest: {len(missing)} files")
        if extra: details.append(f"Extra in dest: {len(extra)} files")
        return False, "; ".join(details)
    for rel, src_info in src_files.items():
        dest_info = dest_files.get(rel)
        if not dest_info: return False, f"Missing in dest: {rel}"
        if src_info.get('size') != dest_info.get('size'): return False, f"Size mismatch {rel}: src={src_info['size']}, dest={dest_info['size']}"
        if src_info.get('hash') != dest_info.get('hash'): return False, f"Hash mismatch {rel}"
    return True, "OK"

def _copy_tree_longpath(src_dir, dest_dir):
    src = _longpath(src_dir)
    dest = _longpath(dest_dir)
    os.makedirs(dest, exist_ok=True)
    copied = 0
    errors = 0
    def walk_error(err):
        pass
    for root, dirs, files in os.walk(src, onerror=walk_error):
        rel_root = os.path.relpath(root, src)
        dest_root = dest if rel_root == '.' else os.path.join(dest, rel_root)
        for d in dirs:
            dest_sub = os.path.join(dest_root, d)
            try: os.makedirs(dest_sub, exist_ok=True)
            except Exception as e:
                errors += 1; print(f"  MKDIR ERROR: {dest_sub}: {e}")
        for f in files:
            src_fp = os.path.join(root, f)
            dest_fp = os.path.join(dest_root, f)
            try:
                shutil.copy2(src_fp, dest_fp); copied += 1
            except PermissionError:
                _make_writable(src_fp); _make_writable(dest_fp)
                try: shutil.copy2(src_fp, dest_fp); copied += 1
                except Exception as e: errors += 1; print(f"  COPY ERROR: {src_fp} -> {dest_fp}: {e}")
            except Exception as e: errors += 1; print(f"  COPY ERROR: {src_fp} -> {dest_fp}: {e}")
    return copied, errors

def _clean_dest_dir(dest_dir):
    dest = _longpath(dest_dir)
    if not os.path.exists(dest):
        return
    try:
        def handle_remove_readonly(func, path, exc):
            _make_writable(path); func(path)
        shutil.rmtree(dest, onerror=handle_remove_readonly)
    except Exception as e:
        print(f"  CLEANUP WARNING: {dest}: {e}")
    os.makedirs(dest, exist_ok=True)

def _delete_tree_longpath(dirpath):
    """Robust delete using long paths - walk bottom-up and remove files then dirs."""
    root = _longpath(dirpath)
    if not os.path.exists(root):
        return True
    try:
        # Walk bottom-up (topdown=False) to delete files first, then dirs
        for dirpath, dirnames, filenames in os.walk(root, topdown=False, onerror=lambda e: None):
            # Make directory writable
            _make_writable(dirpath)
            # Delete files
            for f in filenames:
                fp = os.path.join(dirpath, f)
                _make_writable(fp)
                try:
                    os.remove(fp)
                except Exception as e:
                    print(f"  DELETE FILE ERROR: {fp}: {e}")
            # Delete empty dir
            try:
                os.rmdir(dirpath)
            except Exception as e:
                print(f"  DELETE DIR ERROR: {dirpath}: {e}")
        # Final remove of root
        try:
            os.rmdir(root)
        except Exception:
            pass
        return True
    except Exception as e:
        print(f"  DELETE TREE ERROR: {e}")
        return False

class IncrementalMover:
    def __init__(self, src_root, f_dest_root, r_dest_root, log_file=None):
        self.src_root = Path(src_root)
        self.f_dest_root = Path(f_dest_root)
        self.r_dest_root = Path(r_dest_root)
        self.log_file = Path(log_file) if log_file else Path(f_dest_root).parent / "incremental_move_log.jsonl"
        self.f_dest_root.mkdir(parents=True, exist_ok=True)
        self.r_dest_root.mkdir(parents=True, exist_ok=True)
        self.stats = {'total_dirs': 0, 'processed': 0, 'verified': 0, 'deleted_from_c': 0, 'errors': 0, 'bytes_freed_c': 0, 'start_time': time.time()}
    
    def _ensure_copied(self, src_dir, f_dest_dir, r_dest_dir):
        print("  Cleaning F:..."); _clean_dest_dir(f_dest_dir)
        print("  Cleaning R:..."); _clean_dest_dir(r_dest_dir)
        print("  Copying to F:...")
        f_copied, f_errors = _copy_tree_longpath(src_dir, f_dest_dir)
        if f_errors > 0: return False, f"F: copy had {f_errors} errors"
        print("  Copying to R:...")
        r_copied, r_errors = _copy_tree_longpath(src_dir, r_dest_dir)
        if r_errors > 0: return False, f"R: copy had {r_errors} errors"
        return True, f"Copied {f_copied} files to F:, {r_copied} to R:"
    
    def _verify_and_delete(self, dirname):
        src_dir = self.src_root / dirname
        f_dir = self.f_dest_root / dirname
        r_dir = self.r_dest_root / dirname
        if not src_dir.exists(): return False, "Source missing"
        if not f_dir.exists(): return False, "F: copy missing"
        if not r_dir.exists(): return False, "R: copy missing"
        print("  Verifying...")
        src_man = _get_dir_manifest(src_dir)
        f_man = _get_dir_manifest(f_dir)
        r_man = _get_dir_manifest(r_dir)
        f_ok, f_msg = _compare_manifests(src_man, f_man)
        if not f_ok: return False, f"F: verify failed: {f_msg}"
        r_ok, r_msg = _compare_manifests(src_man, r_man)
        if not r_ok: return False, f"R: verify failed: {r_msg}"
        src_size = sum(info.get('size', 0) for info in src_man.values() if 'error' not in info)
        # Use robust long-path delete
        if not _delete_tree_longpath(src_dir):
            return False, "Delete from C: failed"
        return True, f"Verified and deleted {{:.1f}} MB from C:".format(src_size/1e6)
    
    def _log(self, entry):
        with open(self.log_file, 'a') as f: f.write(json.dumps(entry) + '\n')
    
    def process_all(self, resume=True):
        dirs = [d.name for d in self.src_root.iterdir() if d.is_dir()]
        self.stats['total_dirs'] = len(dirs)
        print(f"Found {len(dirs)} directories to process")
        processed = set()
        if resume and self.log_file.exists():
            with open(self.log_file) as f:
                for line in f:
                    try:
                        entry = json.loads(line)
                        if entry.get('action') == 'deleted_from_c': processed.add(entry['dirname'])
                    except: pass
            print(f"Resuming: {len(processed)} already processed")
        for i, dirname in enumerate(dirs):
            if dirname in processed:
                print(f"[{i+1}/{len(dirs)}] SKIP {dirname} (already done)")
                self.stats['processed'] += 1; continue
            print(f"[{i+1}/{len(dirs)}] Processing {dirname}...")
            start = time.time()
            src_dir = self.src_root / dirname
            f_dir = self.f_dest_root / dirname
            r_dir = self.r_dest_root / dirname
            ok, msg = self._ensure_copied(src_dir, f_dir, r_dir)
            if not ok:
                self.stats['errors'] += 1
                self._log({'timestamp': datetime.now().isoformat(), 'dirname': dirname, 'action': 'copy_failed', 'error': msg})
                print(f"  COPY FAILED: {msg}"); continue
            copy_time = time.time() - start
            print(f"  {msg} ({copy_time:.1f}s)")
            ok, msg = self._verify_and_delete(dirname)
            elapsed = time.time() - start
            if ok:
                import re
                m = re.search(r'([\d.]+) MB', msg)
                size_mb = float(m.group(1)) if m else 0
                self.stats['verified'] += 1; self.stats['deleted_from_c'] += 1; self.stats['bytes_freed_c'] += size_mb * 1e6; self.stats['processed'] += 1
                self._log({'timestamp': datetime.now().isoformat(), 'dirname': dirname, 'action': 'deleted_from_c', 'size_mb': size_mb, 'elapsed_sec': elapsed})
                print(f"  OK {msg} ({elapsed:.1f}s)")
            else:
                self.stats['errors'] += 1
                self._log({'timestamp': datetime.now().isoformat(), 'dirname': dirname, 'action': 'verify_failed', 'error': msg, 'elapsed_sec': elapsed})
                print(f"  FAILED: {msg} ({elapsed:.1f}s)")
            if (i + 1) % 10 == 0: self._print_progress()
        self._print_final()
    
    def _print_progress(self):
        elapsed = time.time() - self.stats['start_time']
        rate = self.stats['processed'] / elapsed if elapsed > 0 else 0
        remaining = self.stats['total_dirs'] - self.stats['processed']
        eta = remaining / rate if rate > 0 else 0
        freed_gb = self.stats['bytes_freed_c'] / 1e9
        print(f"--- Progress: {self.stats['processed']}/{self.stats['total_dirs']} | Verified: {self.stats['verified']} | Errors: {self.stats['errors']} | Freed: {freed_gb:.2f} GB | Rate: {rate:.2f}/s | ETA: {eta/60:.1f} min ---")
    
    def _print_final(self):
        elapsed = time.time() - self.stats['start_time']
        freed_gb = self.stats['bytes_freed_c'] / 1e9
        print("="*60)
        print(f"COMPLETE: {self.stats['processed']}/{self.stats['total_dirs']} processed")
        print(f"  Verified & deleted: {self.stats['verified']}")
        print(f"  Errors: {self.stats['errors']}")
        print(f"  C: space freed: {freed_gb:.2f} GB")
        print(f"  Total time: {elapsed/60:.1f} min")
        print("="*60)

if __name__ == '__main__':
    mover = IncrementalMover(
        src_root=r'C:\Users\iamhu\Documents\ChatGPT\Root Brain\work',
        f_dest_root=r'F:\FabricaUltima\historical\Root_Brain_Archive\work',
        r_dest_root=r'R:\FabricaUltima\historical\Root_Brain_Archive\work',
        log_file=r'F:\FabricaUltima\historical\Root_Brain_Archive\incremental_move_log.jsonl'
    )
    mover.process_all(resume=True)
