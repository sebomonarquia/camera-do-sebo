"""Corrigir recorte, do botão à foto pronta. Sem argumento usa uma foto desenhada; com argumentos: FOTO CONTORNO.png."""
import os,sys,shutil,subprocess,time,json,http.client as H,urllib.request as u
import cv2,numpy as np
from playwright.sync_api import sync_playwright as PW
S='/home/claude/sebo';P='/tmp/corrigir';shutil.rmtree(P,ignore_errors=True);env={**os.environ,'SEBO_FOTOS':P+'/f','SEBO_DADOS':P+'/d','SEBO_FONTE':'nada'};ruim=[]
def ok(n,c):print(('OK   ' if c else 'BAD  ')+n,flush=True);c or ruim.append(n)
sys.path.insert(0,S+'/programa');from acervo import Acervo;import duvida
D=time.strftime('%Y-%m-%d');A=Acervo(P+'/f',P+'/d');N=1000103                 # CD001-C
if len(sys.argv)>2:foto=open(sys.argv[1],'rb').read();a=cv2.imdecode(np.frombuffer(foto,np.uint8),1);bom=cv2.imread(sys.argv[2],0)
else:
  g=np.random.default_rng(3);a=np.full((2212,1659,3),(222,226,228),np.uint8);a[1500:]=(205,210,214);bom=np.zeros((2212,1659),np.uint8)
  cv2.rectangle(a,(330,420),(1330,1290),(70,40,120),-1);cv2.rectangle(a,(330,420),(420,1290),(35,25,40),-1);cv2.rectangle(bom,(330,420),(1330,1290),255,-1)
  for k in range(9):cv2.rectangle(a,(480,480+85*k),(1000+30*(k%4),530+85*k),(int(60+20*k),180,int(230-20*k)),-1)
  c=(830,1690);cv2.circle(a,c,330,(60,120,190),-1,cv2.LINE_AA);cv2.circle(a,c,330,(110,110,115),6,cv2.LINE_AA);cv2.circle(a,c,110,(190,190,195),-1,cv2.LINE_AA);cv2.circle(a,c,42,(212,216,220),-1,cv2.LINE_AA);cv2.circle(bom,c,333,255,-1)
  a=np.clip(cv2.GaussianBlur(a,(0,0),1.5)+g.normal(0,3,a.shape),0,255).astype(np.uint8);foto=cv2.imencode('.jpg',a)[1].tobytes()
n,_,st,_=cv2.connectedComponentsWithStats((bom>127).astype(np.uint8));j=max(range(1,n),key=lambda j:st[j,1]*(st[j,4]>.05*(bom>127).sum()));X,Y,w,h=(int(v) for v in st[j,:4])
A.receber(D,N,'cel1',1,f'{D}T10:00:00',foto);A.receber(D,1,'cel1',1,f'{D}T10:01:00',foto)
p=subprocess.Popen([sys.executable,S+'/programa/programa.py','--quieto'],env=env)
def dados():
  for _ in range(60):
    try:return json.loads(u.urlopen('http://localhost:8790/dados',timeout=5).read())
    except Exception:time.sleep(.5)
def pronto():
  for _ in range(160):
    d=dados()
    if d['pronto'] and not d['fila']:return {f['num']:f for f in d['fotos']}
    time.sleep(.5)
def cod(q,h={'X-Painel':'1'}):c=H.HTTPConnection('127.0.0.1',8790);c.request('POST',q,headers=h);return c.getresponse().status
feita=f'{P}/f/Fotos prontas/{D}/CDs/CD001-C.jpg';ler=lambda:open(feita,'rb').read()
erro=lambda m:duvida.grosso(cv2.resize(((m>127)^(bom>127)).astype(np.uint8),None,fx=1500/max(m.shape),fy=1500/max(m.shape),interpolation=cv2.INTER_AREA))
arq=lambda g=0:f"{P}/d/recortes/{D}/{N}_1_{g}.png"
try:
  pronto()
  B=Acervo(P+'/f',P+'/d');f=B.achar(D,N,'cel1');arqs=os.listdir(f'{P}/d/recortes/{D}');print(arqs);arq0=[x for x in arqs if x.startswith(str(N))][0];CAM=f'{P}/d/recortes/{D}/'+arq0
  ok('contorno guardado para cada foto',len(arqs)==2 and cv2.imread(CAM,0).shape==bom.shape)
  auto=ler();m=bom.copy();cv2.ellipse(m,(X+int(w*.8),Y+int(h*.1)),(int(w*.3),int(h*.3)),20,0,360,0,-1);cv2.imwrite(CAM,m);print('estragado',erro(m))
  with PW() as W:
    b=W.chromium.launch(executable_path=os.environ.get('CHROMIUM'));g=b.new_page(viewport={'width':1366,'height':768},color_scheme='light',device_scale_factor=2);er=[]
    g.on('pageerror',lambda e:er.append(str(e)));g.goto('http://localhost:8790/');g.wait_for_selector('.foto img');g.click('[data-n="CD001-C"]')
    livre=lambda:(g.wait_for_function("$('ctx').textContent&&!ocupado&&(!C||C.vazio||C.feita===C.n)",timeout=90000),g.wait_for_timeout(200))
    t=time.time();g.click('#aco');livre();print('abrir',round(time.time()-t,1),'s |',g.inner_text('#ctx'));g.screenshot(path='/tmp/c1.png')
    ok('achou e corrigiu sozinho','Achei e corrigi' in g.inner_text('#ctx'))
    ok('nada muda na pasta antes de aprovar',ler()==auto)
    g.click('#cdes');livre();g.screenshot(path='/tmp/c2.png')
    r=g.evaluate("(()=>{const r=$('folha').getBoundingClientRect();return[r.x,r.y,r.width,r.height]})()");em=lambda x,y:(r[0]+x/bom.shape[1]*r[2],r[1]+y/bom.shape[0]*r[3])
    f_=((bom>127)&(m<127)).astype(np.uint8);d=cv2.distanceTransform(f_,cv2.DIST_L2,5);y,x=np.unravel_index(int(d.argmax()),d.shape)
    t=time.time();g.mouse.click(*em(x,y));livre();print('clique',round(time.time()-t,1),'s |',g.inner_text('#ctx'));g.screenshot(path='/tmp/c3.png')
    for _ in range(4):
      if g.is_enabled('#cout') and 'x' :
        veu=cv2.imdecode(np.frombuffer(u.urlopen('http://localhost:8790/corrigir/veu?id='+g.evaluate('C.id')).read(),np.uint8),-1)
        q=cv2.resize((veu[...,3]!=165).astype(np.uint8)*255,bom.shape[::-1],interpolation=cv2.INTER_NEAREST)
        if erro(q)<25:break
        g.click('#cout');livre()
    g.click('#cant');g.wait_for_timeout(500);ok('mostra a anterior',g.inner_text('#cleg')=='A anterior');g.click('#cant')
    g.click('#cnao');g.wait_for_timeout(500);ok('Manter a anterior não muda nada',ler()==auto and not g.evaluate("$('c').open") and g.evaluate("$('d').open"))
    # do zero: cercar cada item, tirar com o pincel e desfazer
    g.click('#aco');livre();g.click('#czer');livre();ok('do zero não deixa usar foto vazia',g.is_disabled('#cusa'))
    for i in range(1,n):
      if st[i,4]<.05*(bom>127).sum():continue
      q=[int(v) for v in st[i,:4]];g.mouse.move(*em(q[0]-12,q[1]-12));g.mouse.down();g.mouse.move(*em(q[0]+q[2]//2,q[1]+q[3]//2));g.mouse.move(*em(q[0]+q[2]+12,q[1]+q[3]+12));g.mouse.up();livre()
    g.screenshot(path='/tmp/c4.png')
    nn=g.evaluate('C.n');g.click('#csob');g.click('#cpin');g.mouse.move(*em(X+w*.5,Y+h*.5));g.mouse.down();g.mouse.move(*em(X+w*.6,Y+h*.6));g.screenshot(path='/tmp/c5.png');g.mouse.up();livre();ok('pincel',g.evaluate('C.n')==nn+1)
    g.click('#cdes');livre();g.mouse.move(*em(X+w*.5,Y+h*.5));g.mouse.wheel(0,-300);g.wait_for_timeout(300);ok('rolar aproxima',g.evaluate('zoom')>1)
    g.click('#cusa');g.wait_for_function("!$('c').open",timeout=30000);g.wait_for_timeout(800);g.screenshot(path='/tmp/c6.png')
    e=erro(cv2.imread(CAM,0));ok(f'recorte escolhido está certo (diferença {e:.0f})',e<25);nova=ler();ok('foto pronta trocada, 1500 por 1500',nova!=auto and cv2.imread(feita).shape==(1500,1500,3))
    d=pronto()[N];ok('marcada como corrigida e sem aviso',d['modo']=='corrigida' and d['estado']=='pronta' and not d['duvidas'] and d['conferida']==1)
    ok('botão oferece voltar ao automático',g.inner_text('#ain')=='Voltar ao automático')
    cod(f'/recortar-dia?dia={D}');d=pronto();ok('Recortar de novo as fotos do dia respeita a corrigida',ler()==nova and d[N]['modo']=='corrigida')
    cod(f'/acao?a=girar&dia={D}&num={N}&suf=');d=pronto();G=cv2.imread(feita);ref=np.rot90(cv2.imdecode(np.frombuffer(nova,np.uint8),1),-1);dif=float(np.abs(cv2.resize(G,(300,300),interpolation=cv2.INTER_AREA).astype(float)-cv2.resize(ref,(300,300),interpolation=cv2.INTER_AREA)).mean())
    ok(f'girar mantém a correção (diferença {dif:.1f})',d[N]['modo']=='corrigida' and dif<4)
    g.reload();g.wait_for_selector('.foto img');g.click('[data-n="CD001-C"]');g.click('#aco');livre();ok('abrir de novo parte da corrigida: '+g.inner_text('#ctx'),'já foi corrigida' in g.inner_text('#ctx'));g.keyboard.press('Escape');g.wait_for_timeout(400)
    for _ in range(3):cod(f'/acao?a=girar&dia={D}&num={N}&suf=');pronto()
    cod(f'/acao?a=apagar&dia={D}&num={N}&suf=');cod(f'/restaurar?dia={D}&fotos=CD001-C');d=pronto();ok('apagar e restaurar mantém a correção',d[N]['modo']=='corrigida' and ler()==nova)
    cod(f'/acao?a=recorte&dia={D}&num={N}&suf=');d=pronto();ok('voltar ao automático',d[N]['modo']=='recorte' and ler()==auto)
    k=json.load(open(P+'/d/config.json'))['chave'];import hashlib
    # foto antiga, sem contorno guardado, e livro
    for z in os.listdir(f'{P}/d/recortes/{D}'):os.remove(f'{P}/d/recortes/{D}/{z}')
    g.wait_for_timeout(2500);g.click('#fecha') if g.evaluate("$('d').open") else None;g.click('[data-n="L001"]');g.click('#aco');livre();print('livro antigo |',g.inner_text('#ctx'));ok('foto sem contorno guardado também abre',g.evaluate('!!C'));g.click('#cnao')
    ok('recusa pedido de outra página e correção fechada',cod(f'/corrigir/abrir?dia={D}&num={N}&suf=',{})==403 and cod('/corrigir/usar?id=x')==409 and cod('/corrigir/clicar?id=x&x=1&y=1&mais=1')==409)
    m=b.new_page(viewport={'width':1024,'height':700});m.goto('http://localhost:8790/');m.wait_for_selector('.foto img');m.click('[data-n="CD001-C"]');m.click('#aco');m.wait_for_function("C&&!ocupado",timeout=60000);m.wait_for_timeout(2500);m.screenshot(path='/tmp/c7.png');ok('sem rolagem lateral',m.evaluate('$("c").scrollWidth<=$("c").clientWidth+1'))
    ok('sem erro na tela '+str(er),not er)
finally:p.kill()
print(open(P+'/d/'+[x for x in os.listdir(P+'/d') if x.endswith('.log')][0]).read()[-2500:] if any(x.endswith('.log') for x in os.listdir(P+'/d')) else os.listdir(P+'/d'))
sys.exit(bool(ruim))
