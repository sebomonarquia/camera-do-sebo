"""Extensão da consulta de preço num navegador de verdade, com os sites e o programa do PC de mentira."""
import json,os,shutil,sys,threading,http.server as H
from playwright.sync_api import sync_playwright as PW
B=os.path.dirname(os.path.dirname(os.path.abspath(__file__)));E=B+'/consulta-de-preco';ped=[];resp=[200,{'ok':True,'texto':'Livro preenchido no SGI.'}]
class S(H.BaseHTTPRequestHandler):
    def do_POST(s):
        ped.append((s.path,s.headers.get('X-Painel')));d=json.dumps(resp[1]).encode();s.send_response(resp[0]);s.send_header('Content-Length',str(len(d)));s.end_headers();s.wfile.write(d)
    def log_message(s,*a):pass
srv=H.ThreadingHTTPServer(('127.0.0.1',8790),S);threading.Thread(target=srv.serve_forever,daemon=True).start()
ruim=0
def ok(n,c):
    global ruim;ruim+=not c;print(('OK   ' if c else 'BAD  ')+n)
shutil.rmtree('/tmp/perfil',ignore_errors=True)
with PW() as p:
    c=p.chromium.launch_persistent_context('/tmp/perfil',executable_path=os.environ.get('CHROMIUM'),headless=False,args=['--headless=new','--no-sandbox',f'--disable-extensions-except={E}',f'--load-extension={E}'],viewport={'width':900,'height':620},device_scale_factor=2)
    c.route('https://**',lambda r:r.fulfill(body='<title>site</title>',content_type='text/html'))
    sw=c.service_workers[0] if c.service_workers else c.wait_for_event('serviceworker')
    g=c.new_page();er=[];g.on('pageerror',lambda e:er.append(str(e)));g.goto('chrome-extension://'+sw.url.split('/')[2]+'/pagina.html');n0=len(c.pages)
    def bipa(i):g.bring_to_front();g.fill('#isbn',i);g.keyboard.press('Enter');g.wait_for_timeout(1500)
    bipa('9788535914849');ok('abriu as duas abas e mandou para o SGI: '+g.inner_text('#msg'),len(c.pages)==n0+2 and ped==[('/sgi?isbn=9788535914849','1')] and 'preenchido' in g.inner_text('#msg'))
    bipa('9788563560940');ok('segundo livro reusa as abas',len(c.pages)==n0+2 and len(ped)==2);g.bring_to_front();g.screenshot(path='/tmp/consulta.png')
    resp[1]={'ok':False,'texto':'O SGI está com um cadastro aberto sem gravar.'};bipa('9788535914849');ok('recusa do SGI aparece como erro',g.get_attribute('#msg','class')=='erro' and 'sem gravar' in g.inner_text('#msg'))
    ok('e vira notificação do Windows',g.evaluate("chrome.notifications.getAll().then(x=>'sgi' in x)"))
    resp[0]=400;bipa('9788535914849');ok('programa antigo: pede atualização','atualizado' in g.inner_text('#msg'))
    g.uncheck('#sgi');n=len(ped);bipa('9788535914849');ok('desligado: só as duas abas',len(ped)==n);g.reload();ok('a escolha fica guardada',not g.is_checked('#sgi'))
    srv.shutdown();srv.server_close();g.check('#sgi');bipa('9788535914849');ok('programa fechado: avisa','aberto neste PC' in g.inner_text('#msg'));ok('sem erro na página '+str(er),not er)
sys.exit(ruim>0)
