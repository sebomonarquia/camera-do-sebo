"""Painel de verdade, com fotos de verdade: cabeçalho, seleção, apagar, desfazer, restaurar."""
import os,sys,shutil,subprocess,time,json,glob,re,urllib.request as u
from playwright.sync_api import sync_playwright as PW
S='/home/claude/sebo';P='/tmp/painel';shutil.rmtree(P,ignore_errors=True);env={**os.environ,'SEBO_FOTOS':P+'/f','SEBO_DADOS':P+'/d','SEBO_FONTE':'nada'};ok=lambda n,c:print(('OK   ' if c else 'BAD  ')+n,flush=True)
sys.path.insert(0,S+'/programa');from acervo import Acervo
D=time.strftime('%Y-%m-%d');A=Acervo(P+'/f',P+'/d')
R=[open(f,'rb').read() for f in sorted(glob.glob('/home/claude/foto/in/*.jpg'))]
for n in (1,2,3,4,5,6,7,10):A.receber(D,n,'cel1',1,f'{D}T10:{n:02d}:00',R[(n-1)%7])
A.db.close()
p=subprocess.Popen([sys.executable,S+'/programa/programa.py','--quieto'],env=env)
def dados():
  for _ in range(60):
    try:return json.loads(u.urlopen('http://localhost:8790/dados',timeout=5).read())
    except Exception:time.sleep(.5)
def pronto():
  for _ in range(120):
    d=dados()
    if d['pronto'] and not d['fila']:return d
    time.sleep(.5)
pasta=lambda:sorted(os.listdir(f'{P}/f/Fotos prontas/{D}/Livros'))
try:
  pronto()
  with PW() as w:
    b=w.chromium.launch(executable_path=os.environ.get("CHROMIUM"));g=b.new_page(viewport={'width':1280,'height':860},color_scheme='dark',device_scale_factor=2);er=[]
    g.on('pageerror',lambda e:er.append(str(e)))
    g.goto('http://localhost:8790/');g.wait_for_selector('.foto img');g.wait_for_timeout(1500);g.screenshot(path='/tmp/n1.png')
    v=json.load(open(S+'/programa/versao.json'))['versao']
    ok('Versão '+v+' embaixo do nome',g.inner_text('#ver')=='Versão '+v);ok('sem Procurar atualização',g.get_by_text('Procurar').count()==0 and not g.is_visible('#bver'))
    ok('resumo: '+g.inner_text('#estado'),'8 fotos no dia' in g.inner_text('#estado'));ok('buraco 008 a 009 num quadro só, sem Restaurar','L008 a L009' in g.inner_text('.bur') and g.locator('.bur button').count()==0)
    g.evaluate('window.scrollTo(0,300)');g.wait_for_timeout(200);ok('cabeçalho fixo ao rolar',g.evaluate("document.querySelector('header').getBoundingClientRect().top")==0);g.evaluate('window.scrollTo(0,0)')
    g.click('[data-n="L001"]');ok('clique normal abre a foto grande',g.evaluate("$('d').open"));g.click('#fecha')
    g.click('#bsel')
    for n in('004','005','006'):g.click(f'[data-n="L{n}"]')
    g.hover('[data-n="L002"]');g.wait_for_timeout(5000);g.screenshot(path='/tmp/n2.png')
    ok('seleção sobrevive às atualizações da tela',g.inner_text('#conta')=='3 de 8 selecionadas' and g.locator('.foto[aria-pressed=true]').count()==3)
    ok('caixinha só aparece com o mouse em cima ou marcada',[g.evaluate(f"getComputedStyle(document.querySelector('[data-n=\"L{n}\"] .cx')).opacity") for n in('002','003','004')]==['1','0','1'])
    g.click('#apaga');g.wait_for_timeout(300);g.screenshot(path='/tmp/n3.png');g.click('#pnao');ok('Cancelar na pergunta não apaga',len(pasta())==8 and g.inner_text('#conta')=='3 de 8 selecionadas')
    g.click('#apaga');g.click('#psim');g.wait_for_timeout(1500);g.screenshot(path='/tmp/n4.png');ok('apagou 004 a 006',pasta()==[f'L{n:03d}.jpg' for n in(1,2,3,7,10)] and 'L004 a L006' in g.locator('#grade').inner_text())
    g.click('#recado button');g.wait_for_timeout(500);pronto();g.wait_for_timeout(2500);ok('Desfazer trouxe as três de volta',len(pasta())==8 and g.locator('.foto').count()==8)
    g.click('#bsel');g.click('#todas');ok('Selecionar todas',g.inner_text('#conta')=='8 de 8 selecionadas');g.click('#todas');ok('clicar de novo desmarca',g.inner_text('#conta').startswith('Clique'))
    g.click('#todas');B=Acervo(P+'/f',P+'/d2');B.db.close()
    k=json.load(open(P+'/d/config.json'))['chave'];import hashlib
    u.urlopen(u.Request(f'http://localhost:8790/celular/foto?dia={D}&num=11&versao=1&serie=cel1&hora=&sha={hashlib.sha256(R[2]).hexdigest()}',data=R[2],headers={'X-Chave':k})).read()
    g.wait_for_timeout(4500);ok('foto que chega depois não entra na seleção',g.inner_text('#conta')=='8 de 9 selecionadas' and g.get_attribute('#todas','aria-checked')=='mixed')
    g.click('#todas');g.click('#apaga');ok('pergunta: '+g.inner_text('#pt'),'todas as 9' in g.inner_text('#pt'));g.click('#psim');g.wait_for_timeout(1500);ok('dia vazio',pasta()==[])
    g.reload();g.wait_for_selector('.bur');g.wait_for_timeout(500);g.screenshot(path='/tmp/n5.png');ok('dia todo apagado ainda oferece Restaurar',g.locator('.bur button').count()==2)
    while g.locator('.bur button').count():g.locator('.bur button').first.click();g.wait_for_timeout(2600)
    pronto();ok('Restaurar trouxe tudo',len(pasta())==9)
    g.click('#bsel');g.keyboard.press('Escape');ok('Esc sai da seleção',g.is_visible('#barra'))
    g.click('#brec');g.click('#psim');g.wait_for_timeout(600);ok('Recortar de novo funciona do topo',dados()['fila']>0)
    # versão nova
    g.route('**/dados*',lambda r:(lambda x:r.fulfill(json={**x,'nova':{'estado':'pronta','versao':'9.9','texto':'t'}}))(r.fetch().json()));g.wait_for_timeout(2500);g.screenshot(path='/tmp/n6.png');ok('Atualizar agora só com versão nova',g.is_visible('#bver') and '9.9' in g.inner_text('#chegou'))
    m=b.new_page(viewport={'width':1024,'height':700},color_scheme='light');m.goto('http://localhost:8790/');m.wait_for_selector('.foto');m.wait_for_timeout(1000);m.screenshot(path='/tmp/n7.png');ok('sem rolagem lateral em tela menor',m.evaluate('document.documentElement.scrollWidth<=innerWidth'))
    r=lambda q,h={'X-Painel':'1'}:__import__('http.client').client.HTTPConnection('127.0.0.1',8790)
    import http.client as H
    def cod(q,h):c=H.HTTPConnection('127.0.0.1',8790);c.request('POST',q,headers=h);return c.getresponse().status
    ok('apagar recusa pedido de outra página e nome estranho',cod(f'/apagar?dia={D}&fotos=001',{})==403 and cod(f'/apagar?dia={D}&fotos=../x',{'X-Painel':'1'})==400)
    ok('sem erro na tela '+str(er),not er)
finally:p.kill()
