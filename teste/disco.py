"""Borda dos discos: mordida é refeita, disco bom não muda, pedaço a mais encostado fica (pode ser outro item; quem tira é a pessoa), e caixa ou capa não vira disco. E a faxina dos contornos."""
import sys,os,shutil,time;sys.path[0]='/home/claude/sebo/programa'
from datetime import datetime,timedelta
import cv2,numpy as np,disco,duvida
falhas=0
def ok(n,c):
  global falhas;falhas+=not c;print(('OK   ' if c else 'BAD  ')+n,flush=True)
def cena(incl=.9,ang=20,itens='disco'):
  g=np.random.default_rng(1);b=np.full((1500,1125,3),225,np.uint8);m=np.zeros((1500,1125),np.uint8)
  if itens!='disco':cv2.rectangle(b,(150,150),(950,780),(60,50,120),-1);cv2.rectangle(m,(150,150),(950,780),1,-1);cv2.circle(b,(560,460),260,(180,170,90),-1)
  if itens!='caixa':
    e=((560,1110),(520*incl,520),ang);cv2.ellipse(b,e,(70,120,180),-1,cv2.LINE_AA);cv2.ellipse(b,((560,1110),(170,180),0),(200,200,205),-1);cv2.ellipse(m,e,1,-1)
  return np.clip(cv2.GaussianBlur(b,(0,0),1)+g.normal(0,2.5,b.shape),0,255).astype(np.uint8),m
for incl,ang in((1,0),(.9,20),(.8,70)):
  b,m=cena(incl,ang)
  for nome,f in(('mordida',lambda z:cv2.circle(z,(700,900),90,0,-1)),('lado reto',lambda z:cv2.rectangle(z,(0,1290),(1125,1500),0,-1)),('sobra',lambda z:cv2.circle(z,(330,1300),70,1,-1)),('inteiro',lambda z:z)):
    z=f(m.copy());es=[e for e,_ in disco.achar(b,z.astype(np.float32))];q=(disco.refazer(z.astype(np.float32),es)>.5).astype(np.uint8)
    ok(f'disco {incl} girado {ang}, {nome}: {duvida.grosso(z^m):.0f} para {duvida.grosso(q^m):.0f}',len(es)==1 and (duvida.grosso(m&(1-q)) if nome=='sobra' else duvida.grosso(q^m))<14)
b,m=cena(itens='caixa');ok('caixa com círculo impresso não vira disco',not disco.achar(b,m.astype(np.float32)))
b,m=cena(itens='os dois');z=m.copy();cv2.circle(z,(700,900),90,0,-1);es=[e for e,_ in disco.achar(b,z.astype(np.float32))];q=(disco.refazer(z.astype(np.float32),es)>.5).astype(np.uint8);ok('caixa com disco solto: só o disco é refeito',len(es)==1 and (q[:790]==m[:790]).all() and duvida.grosso(q^m)<14)
# falha fina das redes perto da beirada da caixa não pode virar mordida (aconteceu na 1.9), e a caixa sai igual à do acabamento comum
import tratamento as T
g=m.astype(np.float32);g[768:774,500:700]=0;lab=cv2.cvtColor(b.astype(np.float32)/255,cv2.COLOR_BGR2LAB);es=[e for e,_ in disco.achar(b,g)];g=disco.refazer(g,es)
def cheia(cs):
  z=np.zeros(m.shape,np.uint8)
  for c in cs:cv2.fillPoly(z,[np.round(np.float32(c).reshape(-1,2)).astype(np.int32)],1)
  return z
so=cheia(disco.acabar(T.acabar,lab,g,es)[0]);co=cheia(T.acabar(lab,g)[0]);ok(f'caixa com falha perto da beirada: igual à comum e sem mordida ({duvida.grosso((so^m)[:790]):.0f})',(so[:785]==co[:785]).all() and duvida.grosso((so^m)[:790])<8)
from acervo import Acervo
P='/tmp/disco';shutil.rmtree(P,ignore_errors=True);A=Acervo(P+'/f',P+'/d');dia=lambda n:(datetime.now()-timedelta(days=n)).strftime('%Y-%m-%d')
for n in(5,40):
  A.receber(dia(n),1000103,'c',1,dia(n)+'T10:00:00',b'x');f=A.achar(dia(n),1000103,'c');A.guardar_recorte(f,b'y')
  t=time.time()-n*86400;A.db.execute("UPDATE fotos SET estado='pronta',mexida=? WHERE dia=?",(t,dia(n)));os.utime(A.original(f),(t,t))
A.limpar_antigas();ok('faxina: contorno sai junto com a original, o recente fica',sorted(os.listdir(P+'/d/recortes'))==[dia(5)])
print('TUDO CERTO' if not falhas else f'{falhas} FALHAS');sys.exit(bool(falhas))
