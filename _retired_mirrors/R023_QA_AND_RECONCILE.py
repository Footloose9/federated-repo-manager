# R023 isolated preview: reconcile inherited R021 pages and validate evidence; never change R019/R021.
from pathlib import Path
from urllib.parse import urlsplit, unquote
from html.parser import HTMLParser
import hashlib, json, re, zipfile, subprocess

BASE = Path(__file__).resolve().parent
OLD = Path(r'C:\Users\iamhu\Documents\AbsoluteDefiance_R021_Preview')
R019 = Path(r'C:\Users\iamhu\Documents\AbsoluteDefiance_R019_Preview')
R022 = Path(r'C:\Users\iamhu\OpenClaw\project-brain-local-evidence\PB_ROOT_ABSOLUTE_DEFIANCE_PORTFOLIO_RECONCILIATION_R006_20261019\R022_CONVERSATION_CONTINUITY_AND_ROOT_INTAKE_20261019')
def digest(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as fp:
        for chunk in iter(lambda:fp.read(1048576),b''):h.update(chunk)
    return h.hexdigest().upper()

# Ensure the known R021 identity does not change during the local work.
baseline = {'index.html':'A79B26E7433736543EE3DDA4A74DA38F73EBE3F55DD888AFC96C19D1F79AB640',
'about.html':'ED86CC1E677645B28E3F7879C421AA8C157448A2C8EFFFC1E53EFD3AF67CD315',
'coverage.html':'7221B1DA9E6A36293B90EEBFF01A5BB4F7E282888A16E86EA73E19F9BA558BF5'}
baseline_check={name: {'match': digest(OLD / name)==want, 'actual':digest(OLD / name)} for name,want in baseline.items()}
# Do not repair mismatching originals.
assert all(x['match'] for x in baseline_check.values()), 'R021 baseline changed: halt and inspect'

nav_pattern=re.compile(r'<nav(?=[^>]*id="site-nav")[^>]*>.*?</nav>',re.I|re.S)
links=[('idea.html','The Idea'),('videos.html','Videos'),('timeline.html','Timeline'),('cases/index.html','Cases')]
inherited=['about.html','coverage.html','rights.html','cases/index.html','cases/prison-hair-rules.html','cases/staples-v-gerry.html']
edit_log={}
for rel in inherited:
    dest=BASE/rel
    text=dest.read_text(encoding='utf-8-sig')
    case=rel.startswith('cases/')
    prefix='../' if case else './'
    nav='<nav id="site-nav" class="nav" aria-label="Main navigation">'+''.join(
        '<a href="'+prefix+url+'"'+(' aria-current="page"' if case and title=='Cases' else '')+'>'+title+'</a>'
        for url,title in links)+'</nav>'
    text,count=nav_pattern.subn(lambda m:nav,text,count=1)
    assert count==1,'Main nav not found: '+rel
    corrections={'Â·':'·','â€”':'—','â€“':'–','â†’':'→','â†—':'↗','â€™':'’','â€œ':'“','â€\x9d':'”','Know Your Rights':'Resources','RIGHTS · RECORDS · ACCOUNTABILITY':'THE INDIVIDUAL · THE RECORD','The red-hoodie traffic trial':'Full (Pro Se) Trial: Not Guilty'}
    for bad,good in corrections.items():
        text=text.replace(bad,good)
    text=re.sub(r'R016 is an unpublished review candidate|R021 · Private local review candidate|R021 · Private local editorial preview|R021 · Private local review candidate|R021 · Private local editorial review candidate', 'R023 · Private local review candidate', text)
    # Existing deep documentary pages are retained, with their original exhibits not cleared for publication.
    dest.write_text(text,encoding='utf-8')
    edit_log[rel]={'main_nav_reconciled':True,'bytes':dest.stat().st_size}

# R022 continuity receipt verification on exact local bytes
receipt=(R022/'R022_SHA256_RECEIPT.txt').read_text(encoding='utf-8-sig')
receipt_checks={}
for line in receipt.splitlines():
    cols=line.split('\t')
    if len(cols)==3 and re.fullmatch(r'[0-9A-Fa-f]{64}',cols[2]):
        name,size,sha=cols
        p=R022/name
        receipt_checks[name]={'present':p.is_file(),'size_match':p.is_file() and p.stat().st_size==int(size),'hash_match':p.is_file() and digest(p)==sha.upper()}
zip_path=R022/'R022_ABSOLUTE_DEFIANCE_CONTINUITY_PRIVATE.zip'
with zipfile.ZipFile(zip_path) as z:
    zip_check={'entry_count':len(z.infolist()),'crc_error':z.testzip()}
assert all(v['present'] and v['size_match'] and v['hash_match'] for v in receipt_checks.values()), 'R022 receipt mismatch'
assert zip_check['entry_count']==51 and zip_check['crc_error'] is None

class LocalLinks(HTMLParser):
    def __init__(self):
        super().__init__();self.refs=[];self.ids=set();self.noindex=False
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if 'id' in a:self.ids.add(a['id'])
        if tag in ('a','link','script','img'):
            v=a.get('href') or a.get('src')
            if v:self.refs.append(v)
        if tag=='meta' and a.get('name','').lower()=='robots' and 'noindex' in a.get('content','').lower():
            self.noindex=True

html_pages=sorted(BASE.rglob('*.html'))
parsers={}
for path in html_pages:
    parser=LocalLinks();parser.feed(path.read_text(encoding='utf-8-sig'));parsers[path.resolve()]=parser
broken=[];anchor_errors=[]
for path,parsed in parsers.items():
    if not parsed.noindex:broken.append({'from':str(path.relative_to(BASE)),'reason':'NOINDEX_MISSING'})
    for ref in parsed.refs:
        if ref.startswith(('mailto:','tel:','data:','javascript:','//')):continue
        u=urlsplit(ref)
        if u.scheme in ('http','https'):continue
        target=(path.parent/unquote(u.path)).resolve() if u.path else path
        if not target.is_file():
            broken.append({'from':str(path.relative_to(BASE)),'reference':ref,'reason':'TARGET_MISSING'})
        elif u.fragment and target.suffix.lower()=='.html':
            p=parsers.get(target)
            if p and unquote(u.fragment) not in p.ids:
                anchor_errors.append({'from':str(path.relative_to(BASE)),'reference':ref})
for name in ('video-catalog.json','event-index.json'):
    json.loads((BASE/'data'/name).read_text(encoding='utf-8-sig'))
cat=json.loads((BASE/'data/video-catalog.json').read_text(encoding='utf-8-sig'))
evs=json.loads((BASE/'data/event-index.json').read_text(encoding='utf-8-sig'))
assert len(cat['items'])==3 and sum(bool(x['original_publisher_title']) for x in cat['items'])==2
assert all(x['original_publisher_title'] != 'The red-hoodie traffic trial' for x in cat['items'])
legacy_alias=[]
for path in html_pages:
    txt=path.read_text(encoding='utf-8-sig').lower()
    if 'red-hoodie' in txt or 'red hoodie' in txt:legacy_alias.append(str(path.relative_to(BASE)))
node=subprocess.run(['node','--check',str(BASE/'assets/catalog.js')],capture_output=True,text=True)
report={'schema':'ABSOLUTE_DEFIANCE_R023_ISOLATED_QA_V1','base':'R021 private preview copy','r021_baseline':baseline_check,'r019_home_sha256':digest(R019/'index.html'),'r022_receipt':receipt_checks,'r022_zip':zip_check,'page_count':len(html_pages),'pages':[str(p.relative_to(BASE)) for p in html_pages],'reconciled_pages':edit_log,'broken_local_targets':broken,'broken_fragment_ids':anchor_errors,'legacy_alias_pages':legacy_alias,'catalog_entries':len(cat['items']),'creator_title_seed_count':2,'timeline_events':len(evs['events']),'node_catalog_syntax':node.returncode==0,'node_stderr':node.stderr,'external_links_checked':False,'interactive_browser_tested':False,'publication_approved':False,'manuscript_images_publication_cleared':False,'canonical_root_adopted':False,'channel_metadata_complete':False}
(BASE/'R023_QA_REPORT.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
manifest=[]
for path in sorted(BASE.rglob('*')):
    if path.is_file() and path.name!='R023_SHA256_MANIFEST.tsv':
        manifest.append(str(path.relative_to(BASE)).replace('\\','/')+'\t'+str(path.stat().st_size)+'\t'+digest(path))
(BASE/'R023_SHA256_MANIFEST.tsv').write_text('relative_path\tbytes\tsha256\n'+'\n'.join(manifest)+'\n',encoding='utf-8')
print(json.dumps({'r022_integrity':all(x['hash_match'] for x in receipt_checks.values()),'zip':zip_check,'r021_unchanged':all(x['match'] for x in baseline_check.values()),'pages':len(html_pages),'broken_links':len(broken),'broken_anchors':len(anchor_errors),'alias_pages':legacy_alias,'node_check':node.returncode,'catalog':len(cat['items']),'events':len(evs['events']),'report':str(BASE/'R023_QA_REPORT.json')},indent=2))
if broken or anchor_errors or legacy_alias or node.returncode:
    raise SystemExit(2)
