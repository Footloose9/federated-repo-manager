"""R324 media scan: count image/video files and bytes per drive (no writes to those drives)."""
import os, time, json
MED = {'jpg','jpeg','png','gif','webp','bmp','tif','tiff','heic','heif','avif','raw','cr2','nef','arw','svg','mp4','mov','avi','mkv','wmv','m4v','mpg','mpeg','3gp','webm','flv','mts','m2ts','vob'}
SKIP = {'.git','node_modules','__pycache__','$RECYCLE.BIN','System Volume Information'}
OUT = 'C:/Users/iamhu/AppData/Local/hermes/cache/scratch/media_scan.json'
res = {}
for tag, root in (('F','F:/'),('R','R:/'),('C','C:/Users/iamhu')):
    n = 0; b = 0; t1 = time.time()
    for dp, dn, fn in os.walk(root, onerror=lambda e: None):
        dn[:] = [d for d in dn if d not in SKIP]
        for f in fn:
            ext = f.rsplit('.',1)[-1].lower() if '.' in f else ''
            if ext in MED:
                try: b += os.path.getsize(os.path.join(dp,f)); n += 1
                except OSError: pass
    res[tag] = {'files': n, 'GB': round(b/1e9,2), 'sec': round(time.time()-t1,1)}
    json.dump(res, open(OUT,'w'))
    print(tag, res[tag], flush=True)
