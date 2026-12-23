import subprocess,os,shutil,json,time,threading,http.server,functools,urllib.request as u,sys,hashlib
B='/home/claude/sebo';T='/tmp/atu';shutil.rmtree(T,ignore_errors=True);os.makedirs(T+'/app');W='/tmp/atu/site'
baixados=[]
class H(http.server.SimpleHTTPRequestHandler):
  def __init__(s,*a):super().__init__(*a,directory=W)
  def log_message(s,*a):baixados.append(s.path)
os.makedirs(W);threading.Thread(target=http.server.ThreadingHTTPServer(('127.0.0.1',8899),H).serve_forever,daemon=True).start()
ok=lambda n,c:print(('OK   ' if c else 'BAD  ')+n,flush=True)
fonte=T+'/fonte';shutil.copytree(B,fonte,ignore=shutil.ignore_patterns('bin','__pycache__'))
def pub(n,muda=None,chave=None):
  P=fonte+'/programa';shutil.rmtree(P);shutil.copytree(B+'/programa',P,ignore=shutil.ignore_patterns('__pycache__'))
  if muda:muda(P)
  e={**os.environ};
  if chave:e['SEBO_CHAVE']=chave
  subprocess.run(['python3',fonte+'/publicar/publicar.py',str(n),f'1.{n}','teste',W],check=True,env=e,stdout=subprocess.DEVNULL)
pub(3);shutil.copytree(W+'/programa',T+'/app/programa');shutil.copy(B+'/iniciar.py',T+'/app/')
env={**os.environ,'SEBO_FONTE':'http://127.0.0.1:8899','SEBO_DADOS':T+'/d','SEBO_FOTOS':T+'/f'}
liga=lambda:subprocess.Popen(['python3',T+'/app/iniciar.py','--quieto'],env=env,start_new_session=True)
def D(t=60):
  f=time.time()+t
  while time.time()<f:
    try:
      d=json.loads(u.urlopen('http://localhost:8790/dados',timeout=3).read())
      if d['pronto']:return d
    except Exception:pass
    time.sleep(.5)
def post(p):return u.urlopen(u.Request('http://localhost:8790'+p,data=b'',headers={'X-Painel':'1'}),timeout=5).read()
def procurar():
  post('/atualizar?o=procurar');time.sleep(1)
  for _ in range(60):
    e=D()['nova']['estado']
    if e in('pronta','erro','em dia'):return e
    time.sleep(.5)
def aplicar(n,t=60):
  post('/atualizar?o=aplicar');f=time.time()+t
  while time.time()<f:
    time.sleep(1);d=D()
    if d and d['versao']['n']==n:return True
  return False
p=liga();shutil.copy('/home/claude/foto/in/001.jpg',T+'/x.jpg');D();os.chmod(T+'/x.jpg',0o644);shutil.move(T+'/x.jpg',T+'/f/Fotos novas/x.jpg');time.sleep(10)
ok('sem novidade: em dia',procurar()=='em dia')
baixados.clear();marca=lambda t:lambda P:open(P+'/paginas/painel.html','a').write('<!--'+t+'-->')
pub(4,marca('v4'));e=procurar();ok(f'baixou so o que mudou: {[b for b in baixados if "programa/" in b]}',e=='pronta' and sum('programa/' in b for b in baixados)==2)
ok('entrou a versao 4, fotos no lugar',aplicar(4) and b'v4' in u.urlopen('http://localhost:8790/').read() and len(json.loads(u.urlopen('http://localhost:8790/dados?dia='+D()['dias'][0]).read())['fotos'])==1)
pub(5,marca('v5'))
open(W+'/programa/paginas/painel.html','a').write('invasor');ok('arquivo adulterado: recusado',procurar()=='erro' and D()['versao']['n']==4)
open(T+'/falsa.key','w').write('11'*32);pub(6,marca('falsa'),T+'/falsa.key');ok('assinatura de outra chave: recusada',procurar()=='erro')
pub(2);ok('versao antiga assinada: ignorada',procurar()=='em dia')
pub(7,lambda P:open(P+'/programa.py','w').write('isto nao e python('));ok('versao 7 quebrada baixa',procurar()=='pronta');post('/atualizar?o=aplicar');time.sleep(9);ok('versao que nao abre: voltou sozinho para a 4',D()['versao']['n']==4)
ok('versao ruim nao volta a ser oferecida',procurar()=='em dia')
pub(8,lambda P:os.remove(P+'/modelos/sam_enc.onnx'));procurar();post('/atualizar?o=aplicar');time.sleep(5);t=time.time();
while time.time()-t<340:
  d=None
  try:d=json.loads(u.urlopen('http://localhost:8790/dados',timeout=2).read())
  except Exception:pass
  if d and d['pronto'] and d['versao']['n']==4:break
  time.sleep(2)
ok(f'versao que abre mas nao trata fotos: voltou para a 4 em {time.time()-t:.0f}s',bool(d) and d['versao']['n']==4 and d['pronto'])
post('/sair');ok('sair encerra tudo',p.wait(15)==0)
os.rename(T+'/app/programa',T+'/app/programa_anterior') if not os.path.isdir(T+'/app/programa_anterior') else (shutil.rmtree(T+'/app/programa_anterior'),os.rename(T+'/app/programa',T+'/app/programa_anterior'))
p=liga();ok('queda de luz no meio da troca: abre',bool(D()) and D()['versao']['n']==4)
pub(9,marca('v9'));procurar();ok('depois de tudo, versao boa entra',aplicar(9));post('/sair');p.wait(15)
sys.path.insert(0,B+'/programa');import atualizar as A;from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey as K
b=True
for i in range(25):
  k=K.generate();c=k.public_key().public_bytes_raw();m=os.urandom(i*9);s=k.sign(m);b&=A.assinatura_vale(c,m,s) and not A.assinatura_vale(c,m+b'x',s) and not A.assinatura_vale(c,m,s[:40]+bytes([s[40]^1])+s[41:])
ok('assinatura confere com a biblioteca de referencia',b)
