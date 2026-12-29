import br.monarquia.camera.Rede;
import java.io.*;import java.net.*;import java.util.*;
public class TesteRede{public static void main(String[] a)throws Exception{
 Rede r=new Rede(new Rede.Abridor(){public HttpURLConnection abrir(URL u)throws IOException{return(HttpURLConnection)u.openConnection(Proxy.NO_PROXY);}public void prender(DatagramSocket s){}});
 Rede.Pc p=r.procurar("",null,true);System.out.println("achou pela rede: "+(p==null?"nao":p.endereco+" "+p.nome));if(p==null)p=r.ola("127.0.0.1",2000);
 System.out.println("codigo errado: "+r.parear(p.endereco,"000000"));String k=r.parear(p.endereco,a[0]);System.out.println("pareou: "+(k!=null));
 String d=a[1],s="serie-teste";System.out.println("oi "+r.oi(p.endereco,k,d,7)+" chave ruim "+r.oi(p.endereco,"x",d,0));
 for(int i=1;i<=7;i++){File f=new File("/home/claude/foto/in/00"+i+".jpg");System.out.print(r.enviar(p.endereco,k,s,d,i,1,d+"T10:0"+i+":00.000",f,7-i)+" ");}
 File f1=new File("/home/claude/foto/in/001.jpg");System.out.println("| repetido "+r.enviar(p.endereco,k,s,d,1,1,d+"T10:01:00.000",f1,0));
 System.out.println("outro celular mesmo numero "+r.enviar(p.endereco,k,"outro-cel",d,1,1,d+"T10:01:00.000",f1,0));
 System.out.println("apaga 4 "+r.apagar(p.endereco,k,s,d,4,1)+" refaz 2 "+r.enviar(p.endereco,k,s,d,2,2,d+"T11:00:00.000",new File("/home/claude/foto/in/003.jpg"),0));
 for(int t=0;t<60;t++){Thread.sleep(1000);int n=0;for(Rede.Situacao x:r.situacao(p.endereco,k,s,d))if(x.estado.equals("pronta")||x.estado.equals("duvida"))n++;if(n==6)break;}
 for(Rede.Situacao x:r.situacao(p.endereco,k,s,d))System.out.println(x.num+" v"+x.versao+" "+x.estado+" "+x.duvidas+" mini "+(r.mini(p.endereco,k,s,d,x.num).length)+"b");
 int cd=1000101;System.out.println("CD001-A "+r.enviar(p.endereco,k,s,d,cd,1,d+"T12:00:00.000",f1,0)+" ultimos: "+r.oi(p.endereco,k,d,0)+" "+Arrays.toString(r.ultimos));
 for(int t=0;t<30;t++){Thread.sleep(1000);for(Rede.Situacao x:r.situacao(p.endereco,k,s,d))if(x.num==cd&&x.estado.matches("pronta|duvida")){System.out.println("CD tratado, mini "+r.mini(p.endereco,k,s,d,cd).length+"b");return;}}
 System.out.println("CD NAO FOI TRATADO");
}}
