package com.inlikeflynn.studioai;

import java.io.*;
import java.util.*;

public final class Engine {
    public static final String[] GENRES={"Trap","Hip-hop","Pop","EDM","House","Rock","Cinematic","Ambient","R&B","Jazz","Country","Metal"};
    public static final String[] KEYS={"C","C#","D","D#","E","F","F#","G","G#","A","A#","B"};
    public static final String[] SCALES={"Natural minor","Major","Harmonic minor"};
    public static final String[] LANES={"Melody","Chords","Drums","808 / Bass"};
    static final int PPQ=480,BAR=1920,END=7680;
    static final int[][] SCALE={{0,2,3,5,7,8,10},{0,2,4,5,7,9,11},{0,2,3,5,7,8,11}};
    static final int[][][] PROG={
        {{0,0,5,4},{0,5,0,6}},{{0,3,5,4},{0,0,3,5}},{{0,5,3,4},{0,3,4,0}},
        {{0,5,6,4},{0,3,5,4}},{{0,3,4,5},{0,5,3,4}},{{0,3,4,0},{0,5,3,4}},
        {{0,6,3,5},{0,4,6,5}},{{0,5,3,6},{0,3,0,5}},{{0,3,5,4},{0,6,3,4}},
        {{0,2,5,1},{0,3,6,4}},{{0,4,5,0},{0,5,4,0}},{{0,0,6,5},{0,5,6,4}}};
    static final int[][][] RHYTHM={
        {{0,3,6,10},{0,2,7,9}},{{0,4,7,11},{0,2,6,10}},{{0,2,4,6,8,10},{0,3,5,7,9,12}},
        {{0,4,8,10,12,14},{0,2,6,8,10,14}},{{0,4,8,12},{2,6,10,14}},{{0,2,4,8,10,12},{0,3,6,9,12}},
        {{0,6,10},{0,4,8,12}},{{0,7},{0,5,12}},{{0,3,7,11},{0,5,8,12}},
        {{0,3,5,9,12},{0,4,7,10,13}},{{0,2,4,6,8,12},{0,3,6,9,12}},{{0,2,4,6,8,10,12},{0,3,5,7,9,11,13}}};
    public static final class Note {
        public final int start,pitch,length,vel,lane;
        Note(int s,int p,int l,int v,int a){start=s;pitch=p;length=l;vel=v;lane=a;}
    }
    public static final class Pattern {
        public final ArrayList<Note> notes=new ArrayList<>();
        public final int bpm,key,scale,genre,seed;
        Pattern(int b,int k,int s,int g,int n){bpm=b;key=k;scale=s;genre=g;seed=n;}
        void add(int s,int p,int length,int v,int lane){notes.add(new Note(s,Math.max(0,Math.min(127,p)),Math.max(1,Math.min(length,END-s)),v,lane));}
        public int count(int lane){int n=0;for(Note a:notes)if(a.lane==lane)n++;return n;}
    }
    static int degree(int tonic,int[] scale,int d){return tonic+scale[Math.floorMod(d,7)]+12*Math.floorDiv(d,7);}
    static int nearChord(int target,int tonic,int[] tones){int best=tones[0],err=999;for(int a:tones)for(int o=-12;o<=12;o+=12){int q=a+o;if(q<tonic-2||q>tonic+12)continue;int e=Math.abs(target-q);if(e<err){err=e;best=q;}}return best;}
    static void drums(Pattern p,int at,int step,int pitch,int vel,int len){p.add(at+step*120,pitch,len,vel,2);}
    public static Pattern generate(int bpm,int key,int scale,int genre,int seed){
        if(bpm<40||bpm>240||seed<1||seed>999999)throw new IllegalArgumentException("Tempo 40–240; idea 1–999999");
        Pattern p=new Pattern(bpm,key,scale,genre,seed);
        Random r=new Random(271L*seed+103L*genre+17L*key+scale);
        int[] progression=PROG[genre][r.nextInt(2)],rhythm=RHYTHM[genre][r.nextInt(2)],sc=SCALE[scale];
        int tonic=60+key,head=new int[]{2,4,7,4}[r.nextInt(4)],turn=r.nextBoolean()?1:-1;
        int[] motif={head,head+turn,new int[]{0,2,4}[r.nextInt(3)],new int[]{0,2,4}[r.nextInt(3)]};
        for(int bar=0;bar<4;bar++){
            int at=bar*BAR,d=progression[bar],root=degree(tonic,sc,d),sub=28+Math.floorMod(root-28,12);
            int[] tones={root,degree(tonic,sc,d+2),degree(tonic,sc,d+4)},voice=tones.clone();
            for(int i=0;i<3;i++)voice[i]=49+Math.floorMod(voice[i]-49,12);Arrays.sort(voice);
            boolean punch=genre==0||genre==1||genre==3||genre==4||genre==11;
            if(punch){p.add(at,voice[0],bar%2==0?615:405,68,1);p.add(at,voice[2],bar%2==0?615:405,68,1);}
            else for(int v:voice)p.add(at,v,BAR-66,65,1);
            int[] pitches=new int[rhythm.length];for(int i=0;i<pitches.length;i++){int q=degree(tonic,sc,motif[i%4]+(i>=4?2:0));pitches[i]=i<4?nearChord(q,tonic,tones):q;}
            if(bar%2==1)pitches[pitches.length-1]=nearChord(tonic,tonic,tones);
            if(bar==3&&pitches.length>2)pitches[2]=pitches[pitches.length-1];
            for(int i=0;i<rhythm.length;i++){if(i==rhythm.length-1&&bar==3&&(genre==0||genre==1||genre==8))continue;int gap=(i+1<rhythm.length?rhythm[i+1]:16)-rhythm[i];p.add(at+rhythm[i]*120,pitches[i],Math.min(120*gap-24,(genre==6||genre==7)?720:290),72+(i*11)%25+r.nextInt(15)-7,0);}
            int[] bass;
            if(genre==3||genre==4){for(int s:new int[]{0,4,8,12})drums(p,at,s,36,118,75);for(int s:new int[]{4,12})drums(p,at,s,38,100,54);for(int s=2;s<16;s+=2)drums(p,at,s,42,68,54);if(genre==3)drums(p,at,14,46,82,100);bass=new int[]{0,4,8,12};}
            else if(genre==5||genre==11){for(int s:genre==5?new int[]{0,3,8,11}:new int[]{0,2,4,7,8,10,12,14})drums(p,at,s,36,112,70);for(int s:new int[]{4,12})drums(p,at,s,38,112,75);for(int s=0;s<16;s+=2)drums(p,at,s,42,64,54);bass=new int[]{0,4,8,12};}
            else if(genre==6||genre==7){if(bar%2==1)drums(p,at,8,38,55,54);if(genre==6)drums(p,at,0,49,70,180);bass=new int[]{0,8};}
            else if(genre==8||genre==9){drums(p,at,0,36,95,54);drums(p,at,9,36,82,54);drums(p,at,6,38,88,54);drums(p,at,14,38,76,54);for(int s:new int[]{2,5,8,11,14})drums(p,at,s,42,52,54);bass=new int[]{0,6,10};}
            else{drums(p,at,0,36,112,54);drums(p,at,new int[]{6,10,11}[r.nextInt(3)],36,94,54);drums(p,at,8,38,106,54);for(int s=0;s<16;s+=2)drums(p,at,s,42,66,54);bass=genre==0||genre==1?new int[]{0,7,11}:new int[]{0,4,8,12};}
            for(int i=0;i<bass.length;i++){int shift=i==bass.length-1?new int[]{0,0,tones[2]-tones[0],12}[r.nextInt(4)]:0;p.add(at+bass[i]*120,sub+shift,(genre==3||genre==4)?340:460,88+r.nextInt(23),3);}
        }
        return p;
    }
    static class Event {int tick,priority;byte[] msg;Event(int t,int p,byte... m){tick=t;priority=p;msg=m;}}
    static byte[] bytes(int... a){byte[] b=new byte[a.length];for(int i=0;i<a.length;i++)b[i]=(byte)a[i];return b;}
    static void vlq(OutputStream out,int n)throws IOException{int v=n&127;while((n>>=7)>0)v=(v<<8)|((n&127)|128);for(;;){out.write(v&255);if((v&128)==0)return;v>>=8;}}
    static byte[] meta(int type,byte[] body)throws IOException{ByteArrayOutputStream b=new ByteArrayOutputStream();b.write(255);b.write(type);vlq(b,body.length);b.write(body);return b.toByteArray();}
    static void track(DataOutputStream out,String name,List<Event> e)throws IOException{ByteArrayOutputStream b=new ByteArrayOutputStream();b.write(0);b.write(meta(3,name.getBytes("US-ASCII")));Collections.sort(e,(x,y)->x.tick!=y.tick?Integer.compare(x.tick,y.tick):Integer.compare(x.priority,y.priority));int last=0;for(Event v:e){vlq(b,v.tick-last);b.write(v.msg);last=v.tick;}vlq(b,END-last);b.write(bytes(255,47,0));out.writeBytes("MTrk");out.writeInt(b.size());b.writeTo(out);}
    public static byte[] midi(Pattern p,boolean[] enabled)throws IOException{
        ByteArrayOutputStream b=new ByteArrayOutputStream();DataOutputStream out=new DataOutputStream(b);out.writeBytes("MThd");out.writeInt(6);out.writeShort(1);out.writeShort(5);out.writeShort(PPQ);
        int tempo=(int)Math.round(60000000.0/p.bpm);int[][] fifths={{-3,4,-1,6,1,-4,3,-2,5,0,-5,2},{0,-5,2,-3,4,-1,6,1,-4,3,-2,5}};
        ArrayList<Event> c=new ArrayList<>();c.add(new Event(0,0,meta(81,bytes(tempo>>16,tempo>>8,tempo))));c.add(new Event(0,1,meta(88,bytes(4,2,24,8))));c.add(new Event(0,2,meta(89,bytes(fifths[p.scale==1?1:0][p.key],p.scale==1?0:1))));track(out,"Tempo",c);
        int[] channels={0,1,9,2};int[] programs={10,89,-1,38};String[] tracknames={"Melody","Chords","Drums","808 Bass"};
        for(int lane=0;lane<4;lane++){ArrayList<Event> events=new ArrayList<>();int ch=channels[lane];if(programs[lane]>=0)events.add(new Event(0,0,bytes(192|ch,programs[lane])));if(enabled[lane])for(Note n:p.notes)if(n.lane==lane){events.add(new Event(n.start,2,bytes(144|ch,n.pitch,n.vel)));events.add(new Event(n.start+n.length,1,bytes(128|ch,n.pitch,0)));}track(out,tracknames[lane],events);}out.flush();return b.toByteArray();
    }
    public static short[] render(Pattern p,boolean[] enabled,int sampleRate){
        double tickSec=60.0/(p.bpm*PPQ);int size=(int)Math.ceil(END*tickSec*sampleRate);float[] mix=new float[size];Random noise=new Random(p.seed);
        for(Note n:p.notes){if(!enabled[n.lane])continue;int start=(int)(n.start*tickSec*sampleRate),len=Math.min(size-start,(int)(n.length*tickSec*sampleRate));double hz=440*Math.pow(2,(n.pitch-69)/12.0);if(n.lane==2)len=Math.min(size-start,(int)(sampleRate*(n.pitch==36?.21:n.pitch==38?.16:.07)));
            for(int i=0;i<len;i++){double t=i/(double)sampleRate,env=Math.min(1,i/(.006*sampleRate))*Math.min(1,(len-i)/(.025*sampleRate)),s,amp;
                switch(n.lane){case 0:s=(Math.sin(2*Math.PI*hz*t)+.22*Math.sin(2*Math.PI*2*hz*t))*Math.exp(-6*t);amp=.16;break;case 1:s=(Math.sin(2*Math.PI*hz*t)+.15*Math.sin(2*Math.PI*hz*1.997*t))*Math.min(1,t/.05);amp=.06;break;case 2:if(n.pitch==36){s=Math.sin(2*Math.PI*(50*t+8*(1-Math.exp(-22*t))))*Math.exp(-15*t);amp=.27;}else{s=(noise.nextDouble()*2-1)*Math.exp(-(n.pitch==38?28:85)*t);amp=n.pitch==38?.16:.07;}break;default:s=Math.sin(2*Math.PI*hz*t)+.09*Math.sin(2*Math.PI*hz*2*t);amp=.20;break;}mix[start+i]+=(float)(s*amp*env*n.vel/127.0);
            }
        }short[] pcm=new short[size];for(int i=0;i<size;i++)pcm[i]=(short)(Math.tanh(mix[i]*1.3)*30000);return pcm;
    }
}
