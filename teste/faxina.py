import sys,os,shutil,time;sys.path.insert(0,'/home/claude/sebo/programa')
from acervo import Acervo;from datetime import datetime,timedelta
P='/tmp/fax';shutil.rmtree(P,ignore_errors=True);A=Acervo(P+'/f',P+'/d');dia=lambda n:(datetime.now()-timedelta(days=n)).strftime('%Y-%m-%d')
def por(d,num,idade,estado='pronta'):
  A.receber(d,num,'s',1,'',b'x%d'%num);f=A.achar(d,num,'s');os.makedirs(os.path.dirname(A.pronta(f)),exist_ok=True);open(A.pronta(f),'wb').write(b'p')
  m=time.time()-idade*86400;[os.utime(x,(m,m)) for x in (A.pronta(f),A.original(f))];A.db.execute("UPDATE fotos SET estado=?,mexida=? WHERE dia=? AND num=?",(estado,m,d,num));return A.pronta(f),A.original(f)
c={'61 dias':(por(dia(61),1,61),0),'59 dias':(por(dia(59),1,59),1),'hoje':(por(dia(0),1,0),1),'foto velha que chegou ontem':(por(dia(200),1,1),1),'velha ainda na fila':(por(dia(90),1,90,'fila'),1),'70 dias':(por(dia(70),1,70),0)}
meu=os.path.join(P,'f','Fotos prontas',dia(70),'minha capa.jpg');solta=os.path.join(P,'f','Fotos prontas','Guardar');open(meu,'wb').write(b'm');os.utime(meu,(1,1));os.makedirs(solta);open(solta+'/001.jpg','wb').write(b'm');os.utime(solta+'/001.jpg',(1,1))
print('apagados',A.limpar_antigas())
for k,(fs,fica) in c.items():print('OK  ' if all(os.path.exists(x)==bool(fica) for x in fs) else 'BAD ',k,'fica' if fica else 'sai')
print('OK  ' if os.path.exists(meu) and os.path.exists(solta+'/001.jpg') else 'BAD ','arquivos e pastas criados por voce ficam');print('OK  ' if not os.path.exists(P+'/f/Fotos prontas/'+dia(61)) and dia(61) not in A.dias() else 'BAD ','pasta vazia some e sai do painel')
