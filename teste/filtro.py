"""O filtro entra por último e o resto não muda. Uso: filtro.py PASTA_DO_PROGRAMA PASTA_DO_PROGRAMA_DA_1.4 PASTA_COM_FOTOS_ORIGINAIS [PARTE DE_QUANTAS]"""
import sys,os,glob,importlib.util as U
import cv2,numpy as np
novo,velho,fotos=sys.argv[1:4];sys.path.insert(0,novo)
def mod(p,n):
  s=U.spec_from_file_location(n,p+'/tratamento.py');m=U.module_from_spec(s);s.loader.exec_module(m);return m
ok=lambda n,c:(print(('OK   ' if c else 'BAD  ')+n,flush=True))
N,V=mod(novo,'n'),mod(velho,'v');import filtro as F
tn,tv=N.Tratador(novo+'/modelos'),V.Tratador(velho+'/modelos');L=lambda b:cv2.imdecode(np.frombuffer(b,'u1'),1)
G={}
def espia(t,k):                       # guarda o que cada etapa devolveu, sem refazer a conta
  for nome in('mascara','montar'):
    f=getattr(t,nome)
    def g(*x,f=f,c=k+nome):G[c]=f(*x);return G[c]
    setattr(t,nome,g)
espia(tn,'n');espia(tv,'v')
def quina(im,A):
  m=(A>127).astype('u1');q=F.dobra(im,m);return bool(q is not None and F.lombada_a_vista(m,q))
def variantes(a):
  yield 'normal',a
  yield 'espelhada',a[:,::-1].copy()
  yield 'deitada',cv2.rotate(a,0)
  yield 'cortada',a[:,:a.shape[1]*2//3].copy()
for p in sorted(glob.glob(fotos+'/*.jpg'))[int(sys.argv[4]) if len(sys.argv)>4 else 0::int(sys.argv[5]) if len(sys.argv)>5 else 1]:
  for n,a in variantes(V.abrir(open(p,'rb').read())):
    d=cv2.imencode('.png',a)[1].tobytes()
    try:jv,dw=tv.tratar(d)
    except V.FotoInvalida:print('     sem livro',n);continue
    jn,du=tn.tratar(d);(mv,_),(mn,_),antes,(pr,A)=G['vmascara'],G['nmascara'],G['vmontar'],G['nmontar']
    f=F.aplicar(pr,A);igual=(mv==mn).all() and du==dw and (antes==pr).all() and V.salvar(antes)==jv
    c=quina(pr,A);k=N.salvar(f)==jn and (f[A==0]==pr[A==0]).all() and (f!=pr).any()
    ok(f'{os.path.basename(p)} {n}: recorte e edicao iguais a 1.4 {igual}, filtro so no livro {k}, lombada corrigida {c}',igual and k and not (c and n in('espelhada','deitada')))
# se o filtro falhar, a foto sai como na 1.4
g=F.aplicar;F.aplicar=lambda *a:1/0;d=open(sorted(glob.glob(fotos+'/*.jpg'))[0],'rb').read();ok('filtro com defeito: sai a foto sem filtro',tn.tratar(d)[0]==tv.tratar(d)[0]);F.aplicar=g
