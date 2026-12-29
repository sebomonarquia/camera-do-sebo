import sys,os,shutil,io,json;sys.path.insert(0,'/home/claude/sebo/programa')
import cv2,numpy as np,tratamento as T,livro;from acervo import Acervo;from PIL import Image
ok=lambda n,c:print(('OK   ' if c else 'BAD  ')+n)
t=livro.TratadorLivro('/home/claude/sebo/programa/modelos');J=lambda a:cv2.imencode('.jpg',a,[1,93])[1].tobytes()
R={i:open(f'/home/claude/foto/in/00{i}.jpg','rb').read() for i in range(1,8)}
def cheio(b):
  a=cv2.imdecode(np.frombuffer(b,'u1'),1);return (a.min(2)<250).mean()
# 1 livro encostado/cortado em cada lado
for i in (1,4,5,6):
  a=T.abrir(R[i]);m,_=t.mascara(a);x,y,w,h=cv2.boundingRect((m>127).astype('u1'))
  for n,c in dict(baixo=a[:y+h-40],topo=a[y+40:],dir=a[:,:x+w-30],esq=a[:,x+30:],encosta=a[:,:x+w+4],justo=a[y:y+h,x:x+w]).items():
    try:b,d=t.tratar(J(c));f=cheio(b);ok(f'livro {i} {n}: preenche {f:.2f} {d}',f>.3 and len(d)>0)
    except T.FotoInvalida as e:ok(f'livro {i} {n}: {e}',False)
# EXIF: foto deitada com anotacao sai em pe e igual
im=Image.open(io.BytesIO(R[2]));base=cv2.imdecode(np.frombuffer(t.tratar(R[2])[0],'u1'),0)
for o,op in {6:Image.ROTATE_90,8:Image.ROTATE_270,3:Image.ROTATE_180}.items():
  e=Image.Exif();e[274]=o;b=io.BytesIO();im.transpose(op).save(b,'JPEG',quality=95,exif=e,icc_profile=im.info.get('icc_profile'));s=t.tratar(b.getvalue())[0]
  ok(f'EXIF {o} em pe, sem exif, dif {np.abs(cv2.imdecode(np.frombuffer(s,"u1"),0).astype(int)-base).mean():.1f}',np.abs(cv2.imdecode(np.frombuffer(s,'u1'),0).astype(int)-base).mean()<4 and not Image.open(io.BytesIO(s)).getexif())
# banco
P='/tmp/reg';shutil.rmtree(P,ignore_errors=True);A=Acervo(P+'/f',P+'/d');D='2026-12-23';import hashlib;H=lambda b:hashlib.sha256(b).hexdigest()
ler=lambda n:open(f'{P}/f/Fotos originais/{D}/Livros/{n}.jpg','rb').read()
A.receber(D,1,'a',1,'',b'um');r=A.receber(D,1,'a',1,'',b'outra');ok('2 mesma etiqueta, bytes diferentes: guarda as duas',ler('L001')==b'um' and ler('L001b')==b'outra' and r==H(b'outra'))
ok('2 repetido nao duplica',A.receber(D,1,'a',1,'',b'outra')==H(b'outra') and len(A.do_dia(D))==2)
A.receber(D,5,'A',1,'',b'cinco');A.apagar(D,5,'B',1);A.receber(D,5,'B',2,'',b'refeita');ok('4 sufixo de outro celular',ler('L005')==b'cinco' and ler('L005b')==b'refeita')
A.db.close();shutil.rmtree(P+'/d');A=Acervo(P+'/f',P+'/d');n=A.receber_da_pasta(D,'',b'nova');A.receber(D,1,'z',1,'',b'zz');ok(f'3 banco perdido: proxima vira {n}, nada sobrescrito',n==6 and ler('L001')==b'um' and ler('L005')==b'cinco' and ler('L001c')==b'zz')
A.db.execute("DELETE FROM fotos WHERE serie='z'");A.receber(D,1,'z',1,'',b'zz');ok('2b queda de luz entre arquivo e registro mantem o nome',A.achar(D,1,'z')['sufixo']=='c')
# 5 disco cheio: trabalhador continua
import programa as G,threading,time;est={'pronto':0,'erro':''};shutil.rmtree(P);A=Acervo(P+'/f',P+'/d');import acervo;g=acervo.gravar_seguro;A.receber(D,1,'a',1,'',R[1])
def cheio_(c,d):raise OSError(28,'cheio')
acervo.gravar_seguro=cheio_;th=threading.Thread(target=G.trabalhar,args=(A,est),daemon=True);th.start();time.sleep(9);e1=est['erro'];acervo.gravar_seguro=g;time.sleep(16)
ok('5 disco cheio avisa e retoma: '+e1[:30],bool(e1) and A.do_dia(D)[0]['estado']=='pronta' and est['erro']=='')
