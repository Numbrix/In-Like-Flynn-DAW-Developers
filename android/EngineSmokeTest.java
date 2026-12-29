import com.inlikeflynn.studioai.Engine;
import java.nio.ByteBuffer;
import java.util.Arrays;
public class EngineSmokeTest {
 static void require(boolean condition,String message){if(!condition)throw new AssertionError(message);}
 public static void main(String[] args)throws Exception{
   int checks=0;
   for(int genre=0;genre<Engine.GENRES.length;genre++)for(int key=0;key<12;key++)for(int scale=0;scale<3;scale++){
     Engine.Pattern p=Engine.generate(142,key,scale,genre,12345);
     for(Engine.Note n:p.notes)require(n.pitch>=0&&n.pitch<=127&&n.start>=0&&n.length>0&&n.start+n.length<=7680,"invalid note");
     for(int i=0;i<4;i++)require(p.count(i)>0,"empty lane");
     byte[] m=Engine.midi(p,new boolean[]{true,true,true,true});
     ByteBuffer b=ByteBuffer.wrap(m);
     require(b.getInt()==0x4d546864&&b.getInt()==6&&b.getShort()==1&&b.getShort()==5&&b.getShort()==480,"bad MIDI header");
     for(int i=0;i<5;i++){require(b.getInt()==0x4d54726b,"bad MIDI track");int n=b.getInt();require(n>0&&n<=b.remaining(),"bad MIDI length");b.position(b.position()+n);}
     require(!b.hasRemaining(),"trailing MIDI data");
     require(Arrays.equals(m,Engine.midi(Engine.generate(142,key,scale,genre,12345),new boolean[]{true,true,true,true})),"nonrepeatable");
     checks++;
   }
   Engine.Pattern p=Engine.generate(142,5,0,0,1);short[] pcm=Engine.render(p,new boolean[]{true,true,true,true},24000);boolean audible=false;for(short v:pcm)if(Math.abs(v)>100){audible=true;break;}require(audible,"silent preview");require(pcm.length>100000&&pcm.length<250000,"bad preview length");
   System.out.println("PASS: "+checks+" genre/key/scale combinations; deterministic MIDI, five-track layout and non-silent PCM preview.");
 }
}
