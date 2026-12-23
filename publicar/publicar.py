"""Monta a pasta publicada: lista de arquivos assinada + arquivos. Uso: publicar.py N VERSAO "o que mudou" DESTINO"""
import hashlib,json,os,shutil,sys
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
B=os.path.dirname(os.path.dirname(os.path.abspath(__file__)));n,v,txt,dest=int(sys.argv[1]),sys.argv[2],sys.argv[3],sys.argv[4];P=B+'/programa'
json.dump({'n':n,'versao':v},open(P+'/versao.json','w'))
shutil.rmtree(dest,ignore_errors=True);os.makedirs(dest+'/programa');A={}
for r,ds,fs in os.walk(P):
    ds[:]=[d for d in ds if d!='__pycache__']
    for f in fs:
        p=os.path.join(r,f);nome=os.path.relpath(p,P).replace(os.sep,'/');d=open(p,'rb').read()
        assert not nome.endswith(('.jks','.pem','.key')),nome
        A[nome]={'sha':hashlib.sha256(d).hexdigest(),'tam':len(d)};os.makedirs(os.path.dirname(dest+'/programa/'+nome),exist_ok=True);open(dest+'/programa/'+nome,'wb').write(d)
m=json.dumps({'n':n,'versao':v,'texto':txt,'arquivos':dict(sorted(A.items()))},ensure_ascii=False,indent=1).encode()
k=Ed25519PrivateKey.from_private_bytes(bytes.fromhex(open(os.environ.get('SEBO_CHAVE',B+'/chaves/atualizacao.key')).read().strip()))
open(dest+'/versao.json','wb').write(m);open(dest+'/versao.sig','wb').write(k.sign(m));print('publicado',v,len(A),'arquivos')
