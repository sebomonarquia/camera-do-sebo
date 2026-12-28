"""Categorias da 1.7: numeração, uma pasta para cada, fotos de antes da 1.7, celular antigo, faxina e painel."""
import sys,os,shutil,sqlite3,time,subprocess,json,hashlib,glob,urllib.request as u,http.client as H
S='/home/claude/sebo/programa';sys.path.insert(0,S)
import acervo as M;from acervo import Acervo,codigo,ler_nome,nome_do,valido
P='/tmp/cats';shutil.rmtree(P,ignore_errors=True);D=time.strftime('%Y-%m-%d');falhas=0
def ok(n,c):
  global falhas;falhas+=not c;print(('OK   ' if c else 'BAD  ')+n,flush=True)
def trata(A):
  while (f:=A.proxima()):A.concluir(f,b'p%d'%f['num'],[],'pronta')
arvore=lambda r:sorted(os.path.relpath(os.path.join(a,x),r).replace(os.sep,'/') for a,_,fs in os.walk(r) for x in fs)
c=codigo
ok('nomes',[nome_do(n) for n in(1,c('CD',1,1),c('CD',1,2),c('DVD',12,26),c('LP',1000,3))]==['L001','CD001-A','CD001-B','DVD012-Z','LP1000-C'])
ok('nome vira número de novo',all(ler_nome(nome_do(n)+s)==(n,s) for n in(1,9999,c('CD',1,1),c('DVD',9999,26),c('LP',3,4)) for s in('','b')))
ok('nomes estranhos são recusados',not any(map(ler_nome,('../x','CD001','CD001-a','CD001-AA','DC001-A','000','L','CD000-A',''))))
ok('números impossíveis são recusados',not any(map(valido,(0,-1,10000,c('CD',1,0),c('CD',1,27),c('CD',0,1),4_000_101))))
# dia que começou na 1.6: banco e arquivos no formato antigo
os.makedirs(P+'/d');os.makedirs(P+f'/f/Fotos originais/{D}');os.makedirs(P+f'/f/Fotos prontas/{D}')
b=sqlite3.connect(P+'/d/fotos.db');b.execute("""CREATE TABLE fotos(dia TEXT, num INTEGER, serie TEXT, sufixo TEXT DEFAULT '', versao INTEGER, sha TEXT, hora TEXT,
 estado TEXT, duvidas TEXT DEFAULT '[]', modo TEXT DEFAULT 'recorte', giro INTEGER DEFAULT 0, conferida INTEGER DEFAULT 0, mexida REAL, PRIMARY KEY(dia,num,serie))""")
for n in(1,2,4):
  b.execute("INSERT INTO fotos(dia,num,serie,versao,sha,hora,estado,mexida) VALUES(?,?,'cel',1,?,?,'pronta',?)",(D,n,hashlib.sha256(b'v%d'%n).hexdigest(),D+'T08:0%d'%n,time.time()))
  for r in('originais','prontas'):open(P+f'/f/Fotos {r}/{D}/00{n}.jpg','wb').write(b'v%d'%n)
b.commit();b.close();A=Acervo(P+'/f',P+'/d')
ok('fotos de antes continuam 001, no mesmo lugar',[A.nome(f) for f in A.do_dia(D)]==['001','002','004'] and all(os.path.exists(A.pronta(f)) for f in A.do_dia(D)))
A.receber(D,2,'cel',2,'',b'refeita');A.receber(D,5,'cel',1,'',b'nova');A.receber(D,1,'outro',1,'',b'outro cel')
for it,q in((1,3),(2,2)):
  for k in range(1,q+1):A.receber(D,c('CD',it,k),'cel',1,'',b'cd%d%d'%(it,k))
for k in range(1,5):A.receber(D,c('DVD',1,k),'cel',1,'',b'dvd%d'%k);A.receber(D,c('LP',1,k),'cel',1,'',b'lp%d'%k)
A.receber(D,c('CD',1,1),'outro',1,'',b'cd de outro celular');trata(A)
esp=sorted(['001.jpg','002.jpg','004.jpg','Livros/L001b.jpg','Livros/L005.jpg']+[f'CDs/{x}.jpg' for x in('CD001-A','CD001-Ab','CD001-B','CD001-C','CD002-A','CD002-B')]+[f'DVDs/DVD001-{x}.jpg' for x in'ABCD']+[f'LPs/LP001-{x}.jpg' for x in'ABCD'])
ok('uma pasta por categoria, nas prontas e nas originais',arvore(P+'/f/Fotos prontas/'+D)==esp and arvore(P+'/f/Fotos originais/'+D)==esp)
ok('cada categoria conta separado',A.ultimos(D)=={'L':5,'CD':2,'DVD':1,'LP':1} and A.receber_da_pasta(D,'',b'avulsa')==6)
A.apagar_varias(D,[ler_nome(x) for x in('CD001-B','002')])
A.receber(D,c('CD',4,2),'cel',1,'',b'cd42');trata(A)
bs={x['nome']:(x['vazio'],x['volta']) for x in A.buracos(D,{f['num'] for f in A.do_dia(D)})}
ok('buracos: '+str(bs),bs=={'002':('apagada',['002']),'003':('não chegou',[]),'CD001-B':('apagada',['CD001-B']),'CD003':('não chegou',[]),'CD004-A':('não chegou',[])})
A.restaurar(D,[ler_nome('CD001-B')]);trata(A);ok('restaura no mesmo lugar',os.path.exists(P+f'/f/Fotos prontas/{D}/CDs/CD001-B.jpg'))
A.db.close();shutil.rmtree(P+'/d');A=Acervo(P+'/f',P+'/d');ok('banco perdido: a contagem vem das pastas',A.ultimos(D)=={'L':6,'CD':4,'DVD':1,'LP':1})
A.receber(D,c('CD',2,1),'z',1,'',b'outra');ok('banco perdido: nada é sobrescrito',open(P+f'/f/Fotos originais/{D}/CDs/CD002-A.jpg','rb').read()==b'cd21');A.db.close()
# faxina com pastas
V='2020-01-02';shutil.rmtree(P);A=Acervo(P+'/f',P+'/d')
for n in(1,c('CD',1,1),c('LP',1,2)):A.receber(V,n,'s',1,'',b'x%d'%n)
trata(A);meu=P+f'/f/Fotos prontas/{V}/LPs/meu.jpg';open(meu,'wb').write(b'm')
for a in arvore(P+'/f'):os.utime(P+'/f/'+a,(1,1))
A.db.execute('UPDATE fotos SET mexida=1');A.limpar_antigas();ok('faxina entra nas pastas de categoria e só tira o que é do programa',arvore(P+'/f')==[f'Fotos prontas/{V}/LPs/meu.jpg'] and not os.path.exists(P+f'/f/Fotos originais/{V}'));A.db.close()
# programa e painel de verdade
from playwright.sync_api import sync_playwright as PW
shutil.rmtree(P);p=subprocess.Popen([sys.executable,S+'/programa.py','--quieto'],env={**os.environ,'SEBO_FOTOS':P+'/f','SEBO_DADOS':P+'/d','SEBO_FONTE':'nada'})
F=[open(x,'rb').read() for x in sorted(glob.glob('/home/claude/foto/in/*.jpg'))]
dados=lambda:json.loads(u.urlopen('http://localhost:8790/dados').read())
def pede(m,q,corpo=b'',**h):
  k=H.HTTPConnection('127.0.0.1',8790);k.request(m,q,corpo,h);r=k.getresponse();return r.status,r.read()
try:
  for _ in range(60):
    try:dados();break
    except OSError:time.sleep(.5)
  k={'X-Chave':json.load(open(P+'/d/config.json'))['chave']};i=0
  def manda(n,h):
    global i;f=F[i%7];i+=1;return pede('POST',f'/celular/foto?dia={D}&num={n}&versao=1&serie=cel1&hora={D}T{h}:00.000&sha={hashlib.sha256(f).hexdigest()}',f,**k)[0]
  L=[(1,'10:01'),(c('CD',1,1),'10:02'),(c('CD',1,2),'10:03'),(c('CD',1,3),'10:04'),(2,'10:05'),(c('DVD',1,1),'10:06'),(c('LP',1,1),'10:07'),(c('LP',1,2),'10:08'),(3,'10:09')]
  ok('PC aceita as quatro categorias',all(manda(*x)==200 for x in L));ok('PC recusa número impossível',manda(c('CD',1,0),'11:00')==400)
  o=json.loads(pede('GET',f'/celular/oi?dia={D}',**k)[1]);ok('o celular sabe o último de cada',[o['ultimo'+x] for x in('','CD','DVD','LP')]==[3,1,1,1])
  for _ in range(200):
    d=dados()
    if d['pronto'] and not d['fila']:break
    time.sleep(.5)
  ok('todas tratadas: '+str({f['nome']:f['estado'] for f in d['fotos']}),all(f['estado'] in('pronta','duvida') for f in d['fotos']))
  with PW() as w:
    b=w.chromium.launch(executable_path=os.environ.get('CHROMIUM'));g=b.new_page(viewport={'width':1280,'height':860},color_scheme='dark',device_scale_factor=2);er=[];g.on('pageerror',lambda e:er.append(str(e)))
    g.goto('http://localhost:8790/');g.wait_for_selector('.foto img');g.wait_for_timeout(1500);g.screenshot(path='/tmp/c1.png')
    ns=lambda:g.locator('.leg b').all_inner_texts();fl=lambda x:g.click(f'#filtros [data-c={x}]')
    ok('Todas na ordem em que foram tiradas',ns()==[nome_do(n) for n,_ in L]);ok('contagem nos botões: '+g.inner_text('#filtros').replace('\n',' '),g.locator('#filtros span').all_inner_texts()==['9','3','3','1','2'])
    fl('CD');g.wait_for_timeout(700);g.screenshot(path='/tmp/c2.png');ok('só CDs',ns()==['CD001-A','CD001-B','CD001-C'] and g.inner_text('#pasta')=='Abrir pasta CDs')
    with g.expect_request('**/abrir*') as r:g.click('#pasta')
    ok('Abrir pasta vai para a categoria',r.value.url.endswith('&cat=CD'))
    g.click('#bsel');g.click('#todas');ok('Selecionar todas pega só a categoria',g.inner_text('#conta')=='3 de 3 selecionadas');fl('LP');ok('trocar de categoria limpa a seleção',g.inner_text('#conta').startswith('Clique'))
    fl('CD');g.click('#todas');g.click('#apaga');g.wait_for_timeout(200);g.screenshot(path='/tmp/c3.png');g.click('#psim');g.wait_for_timeout(1500)
    ok('apagou só os CDs',arvore(P+'/f/Fotos prontas/'+D)==['DVDs/DVD001-A.jpg','LPs/LP001-A.jpg','LPs/LP001-B.jpg','Livros/L001.jpg','Livros/L002.jpg','Livros/L003.jpg'] and 'CD001-A a CD001-C' in g.inner_text('.bur'))
    fl('T');g.wait_for_timeout(300);ok('buraco fica no lugar em Todas',g.evaluate("[...document.querySelectorAll('#grade>li')].map(l=>l.querySelector('b').textContent).join()")=='L001,CD001-A a CD001-C,L002,DVD001-A,LP001-A,LP001-B,L003')
    g.click('#recado button');g.wait_for_timeout(1000)
    fl('DVD');g.click('.foto');g.wait_for_timeout(1200);ok('abre a foto grande, sem sair da categoria',g.inner_text('#dt')=='Foto DVD001-A' and g.is_disabled('#prox'));g.click('#fecha')
    g.set_viewport_size({'width':1000,'height':700});g.wait_for_timeout(300);g.screenshot(path='/tmp/c4.png');ok('sem rolagem lateral',g.evaluate('document.documentElement.scrollWidth<=innerWidth'));ok('sem erro na tela '+str(er),not er)
finally:p.kill()
print('TUDO CERTO' if not falhas else f'{falhas} FALHAS');sys.exit(bool(falhas))
