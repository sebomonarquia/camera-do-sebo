from playwright.sync_api import sync_playwright as P
import shutil,time,glob,os,sys
with P() as p:
  b=p.chromium.launch();g=b.new_page(viewport={'width':1280,'height':800});er=[];g.on('pageerror',lambda e:er.append(str(e)));g.on('console',lambda m:er.append(m.text) if m.type=='error' else 0)
  g.goto('http://localhost:8790/');g.wait_for_timeout(1500);g.screenshot(path='/tmp/p1.png')
  g.click('#bligar');g.wait_for_timeout(500);g.screenshot(path='/tmp/p2.png');g.click('#bligar')
  g.click('#bconf');g.wait_for_timeout(1200);g.screenshot(path='/tmp/p3.png');g.click('#aok');g.wait_for_timeout(800);print('dialogo aberto apos aprovar:',g.evaluate("document.getElementById('d').open"),'faixa',g.is_visible('#conferir'))
  g.click('[data-n="003"]');g.click('#ain');g.wait_for_timeout(4000);print(g.inner_text('#ain'));g.click('#agi');g.wait_for_timeout(4000);g.screenshot(path='/tmp/p4.png')
  cod=g.evaluate("D.codigo")
  m=b.new_page(viewport={'width':390,'height':800});m.on('pageerror',lambda e:er.append(str(e)));m.goto('http://localhost:8790/app');m.locator('summary').nth(1).click();m.fill('#c',cod);m.set_input_files('#f',['/home/claude/foto/in/004.jpg','/home/claude/foto/in/006.jpg']);m.click('#e');m.wait_for_timeout(4000);print('navegador:',m.inner_text('#msg'));m.screenshot(path='/tmp/p5.png',full_page=True)
  N='/tmp/João/Fotos do Sebo/Fotos novas/'
  shutil.copy('/home/claude/foto/in/007.jpg',N+'IMG_2.jpg');shutil.copy('/home/claude/foto/in/001.jpg',N+'IMG_1.jpg');open(N+'quebrada.jpg','wb').write(b'x'*5000)
  time.sleep(22);print('pasta novas:',os.listdir(N),[ (f['nome'],f['estado'],f['duvidas']) for f in g.evaluate("fetch('/dados').then(r=>r.json())")['fotos']]);print(er)
