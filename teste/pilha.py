import subprocess,time,json,hashlib,urllib.request as u,os,shutil,signal
P='/tmp/pilha';shutil.rmtree(P,ignore_errors=True);env={**os.environ,'SEBO_FOTOS':P+'/f','SEBO_DADOS':P+'/d'}
go=lambda:subprocess.Popen(['python3','/home/claude/sebo/programa/programa.py','--quieto'],env=env)
def get(p,h={},d=None):return u.urlopen(u.Request('http://localhost:8790'+p,data=d,headers=h),timeout=30).read()
def sobe():
  for _ in range(40):
    try:return json.loads(get('/dados'))
    except Exception:time.sleep(.5)
p=go();c=sobe()['codigo'];k=json.loads(get('/celular/parear?codigo='+c,d=b''))['chave'];D='2026-12-26';R=[open(f'/home/claude/foto/in/00{i}.jpg','rb').read() for i in range(1,8)]
t=time.time()
def manda(n):
  b=R[n%7];return json.loads(get(f'/celular/foto?dia={D}&num={n}&versao=1&serie=cel1&hora={D}T10:00:{n:02d}&sha={hashlib.sha256(b).hexdigest()}',{'X-Chave':k},b))['ok']
print('enviadas',sum(manda(n) for n in range(1,21)),'em %.1fs'%(time.time()-t));time.sleep(12);p.send_signal(signal.SIGKILL);p.wait();print('programa derrubado no meio');p=go();sobe()
print('resto',sum(manda(n) for n in range(15,31)))
while json.loads(get('/dados'))['fila']:time.sleep(2)
d=json.loads(get('/dados'));print(len(d['fotos']),'fotos, buracos',d['buracos'],'total %.0fs'%(time.time()-t))
print('cada numero com o livro certo:',all(hashlib.sha256(open(f'{P}/f/Fotos originais/{D}/Livros/L{n:03d}.jpg','rb').read()).digest()==hashlib.sha256(R[n%7]).digest() for n in range(1,31)))
import cv2,sys,numpy as np;sys.path.insert(0,'/home/claude/sebo/programa');import tratamento as T;tr=T.Tratador('/home/claude/sebo/programa/modelos');ref={i:cv2.imdecode(np.frombuffer(tr.tratar(R[i])[0],'u1'),0) for i in range(7)}
print('prontas certas:',all(cv2.absdiff(cv2.imread(f'{P}/f/Fotos prontas/{D}/Livros/L{n:03d}.jpg',0),ref[n%7]).mean()<2 for n in range(1,31)));p.kill()
