from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.request import Request,urlopen
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timedelta,timezone
from pathlib import Path
import csv,io,json,xml.etree.ElementTree as ET,os,threading,time,sys
os.chdir(Path(__file__).resolve().parent)
KST=timezone(timedelta(hours=9)); IDS=['DGS2','DGS10','DTWEXBGS','VIXCLS','DEXCHUS','JP2','JP10']; FILE=Path('site/snapshot.json'); lock=threading.Lock()
def now():return datetime.now(KST)
def fetch(url):
    with urlopen(Request(url,headers={'User-Agent':'Mozilla/5.0 JPY Treasury Monitor/7.0'}),timeout=25) as r:return r.read()
def fred(id):
    raw=fetch(f'https://fred.stlouisfed.org/graph/fredgraph.csv?id={id}&cosd={now().date()-timedelta(days=370)}').decode(); a=[]
    for row in list(csv.reader(io.StringIO(raw)))[1:]:
        try:a.append({'d':row[0],'v':float(row[1])})
        except (ValueError,IndexError):pass
    if len(a)<2:raise ValueError('insufficient observations')
    return {'id':id,'last':a[-1],'prev':a[-2]}
def records(raw, col, provider, id, datecol=0):
    a=[]
    for row in csv.reader(io.StringIO(raw)):
        try:
            d=row[datecol].strip(); v=float(row[col]); dt=None
            for f in ('%m/%d/%Y','%Y-%m-%d','%Y/%m/%d'):
                try:dt=datetime.strptime(d,f).date();break
                except ValueError:pass
            if dt and dt<=now().date():a.append({'d':str(dt),'v':v})
        except (IndexError,ValueError):pass
    a=sorted({x['d']:x for x in a}.values(),key=lambda x:x['d'])
    if len(a)<2:raise ValueError('insufficient observations: '+provider)
    return dict(id=id,last=a[-1],prev=a[-2],provider=provider)
def csv_named(raw, names, provider,id):
    for row in csv.reader(io.StringIO(raw)):
        for i,v in enumerate(row):
            if v.strip().lower() in names:return records(raw,i,provider,id)
    raise ValueError('column not found: '+provider)
def primary(id):
    if id in ('DGS2','DGS10'):
        y=now().year; raw=fetch(f'https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/{y}/all?type=daily_treasury_yield_curve&field_tdr_date_value={y}&page&_format=csv').decode('utf-8-sig')
        return csv_named(raw,{'2 yr' if id=='DGS2' else '10 yr'},'US Treasury',id)
    if id=='VIXCLS':return csv_named(fetch('https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv').decode('utf-8-sig'),{'close'},'CBOE',id)
    if id in ('JP2','JP10'):
        base='https://www.mof.go.jp/english/policy/jgbs/reference/interest_rate/'
        raw=fetch(base+'jgbcme.csv').decode('utf-8-sig',errors='replace')
        return csv_named(raw,{'2y','2 year','2 years','2-year'} if id=='JP2' else {'10y','10 year','10 years','10-year'},'Japan MOF',id)
    # H.10 weekly release table via HTML, exact country/index row labels
    from html.parser import HTMLParser
    class Table(HTMLParser):
        def __init__(self):super().__init__();self.rows=[];self.row=None;self.cell=None
        def handle_starttag(self,t,a):
            if t=='tr':self.row=[]
            if t in ('td','th') and self.row is not None:self.cell=[]
        def handle_data(self,d):
            if self.cell is not None:self.cell.append(d)
        def handle_endtag(self,t):
            if t in ('td','th') and self.cell is not None:self.row.append(' '.join(''.join(self.cell).split()));self.cell=None
            if t=='tr' and self.row is not None:self.rows.append(self.row);self.row=None
    raw=fetch('https://www.federalreserve.gov/releases/h10/current/').decode(); parser=Table();parser.feed(raw)
    # Dates are read from table headers; no inferred dates. Use FRED if format differs.
    ds=[]
    for row in parser.rows:
        dates=[]
        for v in row:
            for f in ('%d-%b-%y','%d-%b-%Y','%m/%d/%Y','%Y-%m-%d'):
                try:dates.append(str(datetime.strptime(v,f).date()));break
                except ValueError:pass
        if len(dates)>=2:ds=dates;break
    for row in parser.rows:
        if not row:continue
        k=row[0].lower(); match=('china' in k if id=='DEXCHUS' else k.startswith('broad'))
        if not match:continue
        vals=row[-len(ds):] if ds else []; a=[]
        for d,v in zip(ds,vals):
            try:a.append({'d':d,'v':float(v.replace(',',''))})
            except ValueError:pass
        a.sort(key=lambda x:x['d'])
        if len(a)>=2:return dict(id=id,last=a[-1],prev=a[-2],provider='Fed H.10')
    raise ValueError('H.10 format unmatched')
def series(id):
    try:return primary(id)
    except Exception as e:
        if id in ('JP2','JP10'):raise
        try:return {**fred(id),'provider':'FRED'}
        except Exception as f:raise ValueError(f'primary: {e}; FRED: {f}')
def calendar():
    a=json.loads(fetch('https://nfs.faireconomy.media/ff_calendar_thisweek.json'))
    if not isinstance(a,list):raise ValueError('invalid calendar')
    return [x for x in a if x.get('country') in ('USD','JPY','CNY') and x.get('impact') in ('High','Medium') and x.get('date')]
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
        data=load(); data.setdefault('sources',{}); jobs={'fx':fx,'news':news,'calendar':calendar,**{i:lambda i=i:series(i) for i in IDS}}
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
