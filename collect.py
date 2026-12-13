from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.request import Request,urlopen
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timedelta,timezone
from pathlib import Path
import csv,io,json,xml.etree.ElementTree as ET,os,threading,time,sys
os.chdir(Path(__file__).resolve().parent)
KST=timezone(timedelta(hours=9)); IDS=['DGS2','DGS10','DTWEXBGS','VIXCLS','DEXCHUS','IRLTLT01JPM156N']; FILE=Path('site/snapshot.json'); lock=threading.Lock()
def now():return datetime.now(KST)
def fetch(url):
    with urlopen(Request(url,headers={'User-Agent':'JPY Treasury Monitor/2.0'}),timeout=20) as r:return r.read()
def series(id):
    raw=fetch(f'https://fred.stlouisfed.org/graph/fredgraph.csv?id={id}&cosd={now().date()-timedelta(days=370)}').decode(); a=[]
    for row in list(csv.reader(io.StringIO(raw)))[1:]:
        try:a.append({'d':row[0],'v':float(row[1])})
        except (ValueError,IndexError):pass
    if len(a)<2:raise ValueError('insufficient observations')
    return {'id':id,'last':a[-1],'prev':a[-2]}
def fx():
    start=now().date()-timedelta(days=260); j=json.loads(fetch(f'https://api.frankfurter.dev/v1/{start}..?base=USD&symbols=JPY,KRW'))
    a=[{'d':d,'usd':r['KRW'],'jpy':r['JPY'],'cross':100*r['KRW']/r['JPY']} for d,r in sorted(j['rates'].items()) if r.get('JPY',0)>0 and r.get('KRW',0)>0]
    if not a:raise ValueError('empty FX')
    return a
def news():
    from urllib.parse import urlencode
    from email.utils import parsedate_to_datetime
    queries=[('엔화 환율 일본은행 원엔 환율 when:3d','ko','KR','KR:ko'),('yen BOJ exchange rate intervention when:3d','en-US','US','US:en'),('USD JPY Fed Treasury yields when:3d','en-US','US','US:en')]
    result=[]; seen=set(); errors=[]
    for q,hl,gl,ceid in queries:
        try:
            root=ET.fromstring(fetch('https://news.google.com/rss/search?'+urlencode(dict(q=q,hl=hl,gl=gl,ceid=ceid))))
            for x in root.findall('./channel/item')[:15]:
                title=x.findtext('title',''); link=x.findtext('link',''); key=title.casefold().strip()
                if not title or key in seen:continue
                seen.add(key); result.append(dict(title=title,link=link,date=x.findtext('pubDate',''),publisher=x.findtext('source',''),lang=hl))
        except Exception as e:errors.append(str(e))
    if not result:raise ValueError('RSS empty or failed: '+ '; '.join(errors))
    def stamp(x):
        try:return parsedate_to_datetime(x['date']).timestamp()
        except Exception:return 0
    return sorted(result,key=stamp,reverse=True)[:35]
def load():
    try:return json.loads(FILE.read_text())
    except (OSError,ValueError):return {}
def update(slot=None):
    with lock:
        data=load(); data.setdefault('sources',{}); jobs={'fx':fx,'news':news,**{i:lambda i=i:series(i) for i in IDS}}
        with ThreadPoolExecutor(max_workers=8) as p:
            futures={k:p.submit(f) for k,f in jobs.items()}
            for k,f in futures.items():
                old=data['sources'].get(k,{})
                try:data['sources'][k]={'value':f.result(),'updated':now().isoformat(),'status':'ok'}
                except Exception as e:data['sources'][k]={**old,'status':'error','error':str(e)}
        data['attempted']=now().isoformat()
        if slot:data['slot']=slot
        tmp=FILE.with_suffix('.tmp');tmp.write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8');tmp.replace(FILE)
        return data
def due():
    n=now(); d=n.date() if n.hour>=7 else n.date()-timedelta(days=1); h=18 if n.hour>=18 or n.hour<7 else 7
    return f'{d} {h:02}:00 KST'
def scheduler():
    while True:
        slot=due()
        if load().get('slot')!=slot:update(slot)
        time.sleep(15)
class Handler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path=='/snapshot':self.send_json(load());return
        if self.path=='/':self.path='/yen_dashboard.html'
        return super().do_GET()
    def do_POST(self):
        if self.path=='/refresh':self.send_json(update(due()))
        else:self.send_error(404)
    def send_json(self,d):
        b=json.dumps(d,ensure_ascii=False).encode();self.send_response(200);self.send_header('Content-Type','application/json; charset=utf-8');self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(b)
if __name__=='__main__':
    if '--update-only' in sys.argv:update(due());sys.exit()
    threading.Thread(target=scheduler,daemon=True).start();ThreadingHTTPServer(('127.0.0.1',8765),Handler).serve_forever()
