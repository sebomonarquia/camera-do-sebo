"""SGI de mentira: confere o que é digitado, o que nunca é clicado e quando o programa se recusa a mexer."""
import os,sys
B=os.path.dirname(os.path.dirname(os.path.abspath(__file__)));sys.path.insert(0,next(p for p in(B+'/programa',B+'/publicado/programa') if os.path.isdir(p)))
import sgi
from PIL import Image,ImageDraw
sgi.time.sleep=lambda s:None
U=sgi.CONTROLE;I='9788535914849';ruim=0
def ok(n,c):
    global ruim;ruim+=not c;print(('OK   ' if c else 'BAD  ')+n)
class Falso:
    def __init__(s,**k):s.__dict__.update(dict(aberto=True,form=True,titulo='Livros',cheio='',incluir=False,aviso='',achou=True,rouba=99,larg=685,frente_ok=True),**k);s.teclas='';s.cl=[];s.ap=[];s.na=5
    def principal(s):return (1,7) if s.aberto else (None,0)
    def janelas(s,pid):return [(2,'ThunderRT6FormDC',s.titulo)]*s.form+([(9,'#32770',s.aviso)] if s.aviso else [])
    def filhos(s,h):
        if h==9:return [(91,'Button',0,0,9,9),(92,'Button',0,0,9,9)]
        return [(20,U,108,131,733,37)]+[(30+n,U,108+x,137,68,25) for n,x in enumerate((8,75,144,212,280,364,448,524,608))]+[(3,U,108,164,s.larg,505)]
    def texto(s,h):return {91:'&Sim',92:'&Não'}.get(h,'')
    def ligada(s,h):return s.incluir if h==30 else True
    def restaurar(s,h):pass
    def trazer(s,h):s.na=2 if s.frente_ok else 5;return s.frente_ok
    def frente(s):return s.na if len(s.teclas)<s.rouba else 5
    def responde(s,h):return True
    def clicar(s,h,x,y):
        s.cl.append(h)
        if h==30:s.incluir=False;s.cheio=''
    def apertar(s,h):s.ap.append(h);s.aviso='';s.cheio='1984 GEORGE ORWELL'
    def tecla(s,v):
        s.teclas+=chr(v)
        if v==13 and s.achou:s.aviso=s.achou if isinstance(s.achou,str) else 'Cadastro encontrado'
    def foto(s,f,a):
        im=Image.new('RGB',(685,505),'white');d=ImageDraw.Draw(im);d.rectangle((10,33,114,51),fill=(255,255,190));d.line((14,36,14,48),fill=0)
        if s.cheio:d.text((14,78),s.cheio,fill=0)
        return im
def roda(**k):
    w=Falso(**k)
    try:return w,True,sgi.abrir(I,w)
    except sgi.Parou as e:return w,False,str(e)
for t in sgi.TITULOS:
    w,c,m=roda(titulo=t);ok(f'janela "{t}" em branco: digita, Enter e Sim',c and w.teclas==I+'\r' and w.ap==[91] and w.cl==[3] and 'preenchido' in m)
w,c,m=roda(incluir=True,cheio='LIVRO GRAVADO');ok('livro já gravado na tela: clica em Incluir e segue',c and w.cl==[30,3] and w.teclas==I+'\r')
for n,k in {'cadastro sem gravar':{'cheio':'MEU LIVRO'},'SGI fechado':{'aberto':False},'cadastro fechado':{'form':False},'aviso aberto':{'aviso':'Cadastro'},'tela diferente':{'larg':800},'Windows nega a frente':{'frente_ok':False}}.items():
    w,c,m=roda(**k);ok(f'{n}: não digita nada ({m})',not c and not w.teclas and not w.ap and not w.cl)
w,c,m=roda(rouba=5);ok('outra janela na frente: para na hora, sem Enter',not c and len(w.teclas)==5 and not w.ap)
w,c,m=roda(achou=False);ok('SGI sem dados: '+m,c and not w.ap)
w,c,m=roda(achou='Cadastro');ok('pergunta desconhecida fica para a pessoa',c and not w.ap)
sys.exit(ruim>0)
