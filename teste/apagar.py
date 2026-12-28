import sys,os,shutil;sys.path.insert(0,'/home/claude/sebo/programa')
from acervo import Acervo
P='/tmp/apg';shutil.rmtree(P,ignore_errors=True);A=Acervo(P+'/f',P+'/d');D='2026-12-28';ok=lambda n,c:print(('OK   ' if c else 'BAD  ')+n)
def trata():
  while (f:=A.proxima()):A.concluir(f,b'pronta'+str(f['num']).encode(),[],'pronta')
nomes=lambda:[A.nome(f) for f in A.do_dia(D)]
for n in range(1,7):A.receber(D,n,'cel',1,'',b'foto%d'%n)
A.receber(D,2,'outro',1,'',b'outra');trata()
ok('apaga so as escolhidas',A.apagar_varias(D,[(2,''),(4,''),(5,''),(5,''),(99,'')])==3 and nomes()==['L001','L002b','L003','L006'])
ok('some da pasta de prontas, original fica',not os.path.exists(P+f'/f/Fotos prontas/{D}/Livros/L004.jpg') and os.path.exists(P+f'/f/Fotos originais/{D}/Livros/L004.jpg'))
ok('sabe quais voltam',A.apagadas(D)=={2:['L002'],4:['L004'],5:['L005']})
ok('numero nao e reaproveitado',A.receber_da_pasta(D,'',b'nova')==7)
ok('celular reenviando nao ressuscita',bool(A.receber(D,4,'cel',1,'',b'foto4')) and 'L004' not in nomes())
ok('restaura com o mesmo numero',A.restaurar(D,[(4,''),(5,''),(1,'')])==2);trata()
ok('voltou para a pasta de prontas',open(P+f'/f/Fotos prontas/{D}/Livros/L004.jpg','rb').read()==b'pronta4' and 'L004' in nomes())
A.db.execute("UPDATE fotos SET estado='fila' WHERE num=6");f=A.proxima();A.apagar_varias(D,[(6,'')]);A.concluir(f,b'x',[],'pronta');ok('apagada enquanto era tratada nao volta sozinha','L006' not in nomes() and not os.path.exists(A.pronta(f)))
A.apagar_varias(D,[(f['num'],f['sufixo']) for f in A.do_dia(D)]);ok('dia todo apagado continua na lista',A.dias()==[D] and nomes()==[])
shutil.rmtree(P+f'/f/Fotos originais/{D}');ok('sem original nao promete restaurar',A.dias()==[] and A.restaurar(D,[(1,'')])==0 and not any(A.apagadas(D).values()))
A.apagar('2026-12-20',3,'cel',1);ok('apagada no celular antes de chegar nao cria dia',A.dias()==[])
