"""Troca real da 1.8 para a versão nova: fotos já tratadas, banco, celular antigo; e a volta para a 1.8 se a nova não funcionar.
Uso: de18para19.py PASTA_PROGRAMA_1.8 [boa|ruim]"""
import sys,os,shutil,subprocess,threading,http.server,json,time,hashlib,glob,http.client as H
B='/home/claude/sebo';V18=sys.argv[1];modo=sys.argv[2];T='/tmp/troca';shutil.rmtree(T,ignore_errors=True);W=T+'/site';os.makedirs(T+'/app');falhas=0
D=time.strftime('%Y-%m-%d')
def ok(n,c):
  global falhas;falhas+=not c;print(('OK   ' if c else 'BAD  ')+n,flush=True)
class S(http.server.SimpleHTTPRequestHandler):
  def __init__(s,*a):super().__init__(*a,directory=W)
  def log_message(s,*a):pass
os.makedirs(W);threading.Thread(target=http.server.ThreadingHTTPServer(('127.0.0.1',8899),S).serve_forever,daemon=True).start()
shutil.copytree(V18,T+'/app/programa',ignore=shutil.ignore_patterns('__pycache__'));shutil.copy(B+'/iniciar.py',T+'/app/')
fonte=T+'/fonte';shutil.copytree(B+'/programa',fonte+'/programa',ignore=shutil.ignore_patterns('__pycache__'));shutil.copytree(B+'/publicar',fonte+'/publicar')
if modo=='ruim':os.remove(fonte+'/programa/modelos/dvd-maior.onnx')
subprocess.run([sys.executable,fonte+'/publicar/publicar.py','10','1.9','teste',W],check=True,env={**os.environ,'SEBO_CHAVE':B+'/chaves/atualizacao.key'},stdout=subprocess.DEVNULL)
env={**os.environ,'SEBO_FONTE':'http://127.0.0.1:8899','SEBO_DADOS':T+'/João/d','SEBO_FOTOS':T+'/João/Fotos do Sebo'};R=env['SEBO_FOTOS']
liga=lambda:subprocess.Popen([sys.executable,T+'/app/iniciar.py','--quieto'],env=env,start_new_session=True)
def pede(m,q,corpo=b'',**h):
  k=H.HTTPConnection('localhost',8790,timeout=8);k.request(m,q,corpo,h);r=k.getresponse();return r.status,r.read()
def dados(t=90,cond=lambda d:d['pronto'] and not d['fila']):
  f=time.time()+t
  while time.time()<f:
    try:
      d=json.loads(pede('GET','/dados')[1])
      if cond(d):return d
    except Exception:pass
    time.sleep(.5)
F=[open(x,'rb').read() for x in sorted(glob.glob('/home/claude/foto/in/*.jpg'))]
def manda(num,i,v=1):
  f=F[i%len(F)];return pede('POST',f'/celular/foto?dia={D}&num={num}&versao={v}&serie=cel1&hora={D}T10:{i:02d}:00.000&sha={hashlib.sha256(f).hexdigest()}',f,**{'X-Chave':json.load(open(T+'/João/d/config.json'))['chave']})[0]
arq=lambda:{os.path.relpath(os.path.join(a,x),R).replace(os.sep,'/'):hashlib.md5(open(os.path.join(a,x),'rb').read()).hexdigest() for a,_,fs in os.walk(R) for x in fs}
P={'X-Painel':'1'};p=liga()
try:
  d=dados();ok('começa na 1.8',d['versao']['versao']=='1.8')
  ok('1.8 recebe 4 fotos',all(manda(n,n)==200 for n in(1,2,3,4)));dados();s=pede('POST',f'/apagar?dia={D}&fotos=L003',**P);print('apagar',s[0]);dados();antes=arq();print(sorted(antes))
  cfg=open(T+'/João/d/config.json').read()
  pede('POST','/atualizar?o=procurar',**P);d=dados(cond=lambda d:d['nova']['estado'] in('pronta','erro'));ok('1.8 baixou a nova: '+str(d['nova']),d['nova']['estado']=='pronta')
  t=time.time();pede('POST','/atualizar?o=aplicar',**P)
  if modo=='boa':
    d=dados(cond=lambda d:d['versao']['n']==10 and d['pronto']);ok(f'entrou a 1.9 em {time.time()-t:.0f}s',bool(d))
    ok('fotos antigas idênticas, no mesmo lugar',arq()==antes);ok('nomes no painel',[f['nome'] for f in d['fotos']]==['L001','L002','L004'])
    ok('pareamento mantido',json.load(open(T+'/João/d/config.json'))['chave']==json.loads(cfg)['chave'])
    ok('celular ainda na 1.3 continua mandando',manda(5,5)==200);ok('refazer uma foto antiga',manda(2,6,2)==200)
    ok('celular novo manda as categorias',all(manda(n,7+i)==200 for i,n in enumerate((1000101,1000102,2000101,3000101,3000103))))
    d=dados();e=arq();ok('tudo no lugar: '+str([x for x in sorted(e) if x not in antes]),{'Fotos prontas/'+D+x for x in('/Livros/L001.jpg','/Livros/L005.jpg','/CDs/CD001-A.jpg','/CDs/CD001-B.jpg','/DVDs/DVD001-A.jpg','/LPs/LP001-A.jpg','/LPs/LP001-C.jpg')}<=set(e))
    ok('foto refeita trocou só ela',e[f'Fotos prontas/{D}/Livros/L001.jpg']==antes[f'Fotos prontas/{D}/Livros/L001.jpg'] and e.get(f'Fotos originais/{D}/Livros/L002.jpg')!=antes[f'Fotos originais/{D}/Livros/L002.jpg'])
    o=json.loads(pede('GET',f'/celular/oi?dia={D}',**{'X-Chave':json.loads(cfg)['chave']})[1]);ok('oferece o app 1.7: '+str(o),o['apk']['n']==5 if isinstance(o['apk'],dict) else o['apk']==5)
    st,c=pede('GET','/app/camera-do-sebo.apk');ok('app baixado do PC é o publicado',hashlib.sha256(c).digest()==hashlib.sha256(open(B+'/programa/camera-do-sebo.apk','rb').read()).digest())
    pede('POST',f'/restaurar?dia={D}&fotos=L003',**P);dados();ok('restaura foto apagada na 1.8',f'Fotos prontas/{D}/Livros/L003.jpg' in arq())
  else:
    # a nova abre, mas não trata fotos: em até 3 min volta sozinha
    d=dados(20,lambda d:d['versao']['n']==10);print('a nova chegou a abrir:',bool(d))
    if d:print('foto recebida enquanto a 1.9 com defeito estava aberta:',manda(1000101,9),manda(6,9))
    d=dados(260,lambda d:d['versao']['n']==9 and d['pronto'] and not d['fila']);ok(f'voltou para a 1.8 em {time.time()-t:.0f}s',bool(d))
    e=arq();ok('nenhuma foto perdida',all(e.get(k)==v for k,v in antes.items()));print([x for x in sorted(e) if x not in antes])
    ok('1.8 continua recebendo',manda(7,10)==200);d=dados();ok('e tratando: '+str([(f.get('num'),f['estado']) for f in d['fotos']]),any(f['estado'] in('pronta','duvida') and 'num' in f and f['num']==7 for f in d['fotos']))
    pede('POST','/atualizar?o=procurar',**P);time.sleep(3);ok('não oferece a ruim de novo',dados()['nova']['estado']=='em dia')
finally:
  try:pede('POST','/sair',**P);p.wait(10)
  except Exception:p.kill()
  print('--- registro');print('\n'.join(open(T+'/João/d/registro.txt',encoding='utf-8').read().splitlines()[-25:]) if falhas else '')
print('TUDO CERTO' if not falhas else f'{falhas} FALHAS')
