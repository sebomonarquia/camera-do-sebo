"""Abrir o painel, ou voltar para a aba dele, procura versão nova na hora e mostra "Atualizar agora"."""
import subprocess,os,shutil,json,time,threading,http.server,sys,urllib.request as u
from playwright.sync_api import sync_playwright as PW
B='/home/claude/sebo';T='/tmp/abrir';shutil.rmtree(T,ignore_errors=True);W=T+'/site';os.makedirs(W);os.makedirs(T+'/app');pedidos=[];ruim=0
def ok(n,c):
  global ruim;ruim+=not c;print(('OK   ' if c else 'BAD  ')+n,flush=True)
class H(http.server.SimpleHTTPRequestHandler):
  def __init__(s,*a):super().__init__(*a,directory=W)
  def log_message(s,*a):pass
  def do_GET(s):pedidos.append(s.path);super().do_GET()
threading.Thread(target=http.server.ThreadingHTTPServer(('127.0.0.1',8899),H).serve_forever,daemon=True).start()
F=T+'/fonte';shutil.copytree(B+'/programa',F+'/programa',ignore=shutil.ignore_patterns('__pycache__'));shutil.copytree(B+'/publicar',F+'/publicar')
def pub(n):
  open(F+'/programa/paginas/painel.html','a').write(f'<!--{n}-->');subprocess.run([sys.executable,F+'/publicar/publicar.py',str(n),f'9.{n}','teste',W],check=True,env={**os.environ,'SEBO_CHAVE':B+'/chaves/atualizacao.key'},stdout=subprocess.DEVNULL)
pub(100);shutil.copytree(W+'/programa',T+'/app/programa');shutil.copy(B+'/iniciar.py',T+'/app/')
env={**os.environ,'SEBO_FONTE':'http://127.0.0.1:8899','SEBO_DADOS':T+'/d','SEBO_FOTOS':T+'/f'}
def D():
  for _ in range(120):
    try:
      d=json.loads(u.urlopen('http://localhost:8790/dados',timeout=3).read())
      if d['pronto']:return d
    except Exception:pass
    time.sleep(.5)
p=subprocess.Popen([sys.executable,T+'/app/iniciar.py','--quieto'],env=env,start_new_session=True)
procuras=lambda:sum(x=='/versao.json' for x in pedidos)
try:
  D()
  with PW() as w:
    b=w.chromium.launch(executable_path=os.environ.get('CHROMIUM'));g=b.new_page();er=[];g.on('pageerror',lambda e:er.append(str(e)))
    t0=time.time();g.goto('http://localhost:8790/');g.wait_for_timeout(1500);n1=procuras();ok(f'abrir o painel procura na hora ({n1})',n1==1)
    ok('sem novidade, sem botão',not g.is_visible('#bver'))
    for _ in range(5):g.reload()
    g.wait_for_timeout(1000);ok('abrir várias vezes seguidas não repete a busca',procuras()-n1<=1);n2=procuras()   # a de 20 s depois de ligar pode cair aqui
    pub(101);g.wait_for_timeout(max(0,(t0+63-time.time())*1000));g.goto('http://localhost:8790/')
    t=time.time();g.wait_for_selector('#bver:visible',timeout=20000);ok(f'versão nova: botão apareceu {time.time()-t:.0f}s depois de abrir o painel',True)
    n3=procuras();g.reload();g.wait_for_timeout(1000);ok('com a versão pronta não procura de novo, e o botão fica',procuras()==n3 and g.is_visible('#bver'))
    g.click('#bver');f=time.time()+60
    while time.time()<f and (D() or {}).get('versao',{}).get('n')!=101:time.sleep(1)
    ok('Atualizar agora entra na nova',D()['versao']['n']==101)
    # aba que ficou aberta: relógio adiantado, a pessoa volta para ela
    g.goto('http://localhost:8790/');g.wait_for_timeout(2500);n4=procuras()
    volta=lambda:g.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    volta();g.wait_for_timeout(700);ok('voltar logo não procura',procuras()==n4)
    g.evaluate('olhou-=120000');volta();g.wait_for_timeout(1000);ok('voltar para a aba depois de um tempo procura',procuras()==n4+1);ok('sem erro na tela '+str(er),not er)
finally:
  try:u.urlopen(u.Request('http://localhost:8790/sair',data=b'',headers={'X-Painel':'1'}),timeout=5).read();p.wait(10)
  except Exception:p.kill()
print('TUDO CERTO' if not ruim else f'{ruim} FALHAS');sys.exit(bool(ruim))
