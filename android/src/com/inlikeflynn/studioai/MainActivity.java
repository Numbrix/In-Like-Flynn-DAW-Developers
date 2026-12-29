package com.inlikeflynn.studioai;

import android.app.Activity;
import android.content.*;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.media.*;
import android.net.Uri;
import android.os.*;
import android.text.InputType;
import android.view.*;
import android.widget.*;
import java.io.*;
import java.util.*;

public final class MainActivity extends Activity {
    private final int BG=Color.rgb(12,16,25), PANEL=Color.rgb(24,31,44), TEXT=Color.rgb(238,242,250), MUTED=Color.rgb(164,179,200), TEAL=Color.rgb(48,211,184), BLUE=Color.rgb(77,104,205);
    private final Handler handler=new Handler(Looper.getMainLooper());
    private Spinner genre,key,scale;
    private EditText tempo,seed;
    private TextView summary,status;
    private final CheckBox[] lanes=new CheckBox[4];
    private Engine.Pattern pattern;
    private AudioTrack audio;
    private volatile int playToken;
    private byte[] pendingMidi;
    private int dp(float x){return (int)(getResources().getDisplayMetrics().density*x+.5f);}
    private GradientDrawable rounded(int color,int radius){GradientDrawable d=new GradientDrawable();d.setColor(color);d.setCornerRadius(dp(radius));return d;}
    private LinearLayout vertical(){LinearLayout l=new LinearLayout(this);l.setOrientation(LinearLayout.VERTICAL);return l;}
    private TextView text(String value,int size,int color){TextView t=new TextView(this);t.setText(value);t.setTextSize(size);t.setTextColor(color);return t;}
    private void addTitle(LinearLayout p,String s){TextView t=text(s,16,TEXT);t.setTypeface(Typeface.DEFAULT,Typeface.BOLD);t.setPadding(0,dp(12),0,dp(7));p.addView(t);}
    private LinearLayout card(LinearLayout parent){LinearLayout c=vertical();c.setBackground(rounded(PANEL,16));c.setPadding(dp(16),dp(10),dp(16),dp(16));LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-1,-2);lp.bottomMargin=dp(14);parent.addView(c,lp);return c;}
    private Spinner spinner(LinearLayout parent,String label,String[] values,int selected){TextView l=text(label,13,MUTED);l.setPadding(0,dp(8),0,dp(2));parent.addView(l);Spinner s=new Spinner(this);ArrayAdapter<String> a=new ArrayAdapter<>(this,android.R.layout.simple_spinner_item,values);a.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);s.setAdapter(a);s.setSelection(selected);s.setMinimumHeight(dp(43));parent.addView(s,new LinearLayout.LayoutParams(-1,-2));return s;}
    private EditText number(LinearLayout p,String label,String value){TextView l=text(label,13,MUTED);l.setPadding(0,dp(8),0,0);p.addView(l);EditText e=new EditText(this);e.setInputType(InputType.TYPE_CLASS_NUMBER);e.setSingleLine(true);e.setText(value);e.setTextColor(TEXT);e.setTextSize(18);p.addView(e,new LinearLayout.LayoutParams(-1,dp(46)));return e;}
    private Button button(LinearLayout p,String label,int color,Runnable task){Button b=new Button(this);b.setText(label);b.setTextColor(color==TEAL?BG:TEXT);b.setAllCaps(false);b.setTextSize(15);b.setBackgroundTintList(ColorStateList.valueOf(color));b.setOnClickListener(v->task.run());LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-1,dp(53));lp.topMargin=dp(5);p.addView(b,lp);return b;}
    @Override public void onCreate(Bundle saved){super.onCreate(saved);getWindow().setStatusBarColor(BG);getWindow().setNavigationBarColor(BG);getWindow().getDecorView().setSystemUiVisibility(0);
        ScrollView scroll=new ScrollView(this);scroll.setFillViewport(true);scroll.setBackgroundColor(BG);
        LinearLayout root=vertical();root.setPadding(dp(20),dp(20),dp(20),dp(24));scroll.addView(root);
        scroll.setOnApplyWindowInsetsListener((v,in)->{v.setPadding(0,in.getSystemWindowInsetTop(),0,in.getSystemWindowInsetBottom());return in;});
        TextView brand=text("IN LIKE FLYNN",12,TEAL);brand.setTypeface(Typeface.DEFAULT,Typeface.BOLD);brand.setLetterSpacing(.13f);root.addView(brand);
        TextView title=text("Flynn Studio AI",31,TEXT);title.setTypeface(Typeface.DEFAULT,Typeface.BOLD);title.setPadding(0,dp(5),0,0);root.addView(title);
        TextView sub=text("DAW assistant  •  Android 1.1 alpha",14,MUTED);sub.setPadding(0,dp(5),0,dp(19));root.addView(sub);
        LinearLayout setup=card(root);addTitle(setup,"New four-bar idea");genre=spinner(setup,"Groove",Engine.GENRES,0);key=spinner(setup,"Key",Engine.KEYS,5);scale=spinner(setup,"Scale",Engine.SCALES,0);
        LinearLayout numbers=new LinearLayout(this);numbers.setOrientation(LinearLayout.HORIZONTAL);LinearLayout left=vertical(),right=vertical();numbers.addView(left,new LinearLayout.LayoutParams(0,-2,1));numbers.addView(right,new LinearLayout.LayoutParams(0,-2,1));setup.addView(numbers);
        tempo=number(left,"BPM","142");seed=number(right,"Idea number","1");button(setup,"Generate idea",TEAL,()->generate(false));button(setup,"Randomize idea",BLUE,()->generate(true));
        LinearLayout tracks=card(root);addTitle(tracks,"Four-part arrangement");summary=text("",14,MUTED);summary.setPadding(0,dp(2),0,dp(7));tracks.addView(summary);
        for(int i=0;i<4;i++){CheckBox ch=new CheckBox(this);ch.setText(Engine.LANES[i]);ch.setTextColor(TEXT);ch.setTextSize(15);ch.setChecked(true);ch.setButtonTintList(ColorStateList.valueOf(TEAL));ch.setMinHeight(dp(44));tracks.addView(ch);lanes[i]=ch;}
        button(tracks,"Play preview",TEAL,this::preview);button(tracks,"Stop",PANEL,()->stop(true));
        LinearLayout exports=card(root);addTitle(exports,"Export and desktop handoff");button(exports,"Save MIDI file",TEAL,this::saveMidi);button(exports,"Share MIDI to PC",BLUE,this::shareMidi);
        TextView note=text("Use Quick Share or another available sharing app to move the MIDI file to Windows and import it into FL Studio. No direct remote DAW control in this alpha.",13,MUTED);note.setPadding(0,dp(10),0,0);exports.addView(note);
        status=text("Ready.",13,MUTED);status.setPadding(0,dp(3),0,dp(14));root.addView(status);setContentView(scroll);generate(false);
    }
    boolean[] enabled(){boolean[] b=new boolean[4];for(int i=0;i<4;i++)b[i]=lanes[i].isChecked();return b;}
    boolean any(boolean[] b){for(boolean x:b)if(x)return true;return false;}
    private void setStatus(String s){status.setText(s);}
    private void alert(Exception e){String m=e.getMessage();setStatus(m==null?"Operation failed.":m);Toast.makeText(this,m==null?"Operation failed.":m,Toast.LENGTH_LONG).show();}
    private Engine.Pattern current(){
        int b=Integer.parseInt(tempo.getText().toString()),n=Integer.parseInt(seed.getText().toString());
        int k=key.getSelectedItemPosition(),s=scale.getSelectedItemPosition(),g=genre.getSelectedItemPosition();
        if(pattern==null||pattern.bpm!=b||pattern.seed!=n||pattern.key!=k||pattern.scale!=s||pattern.genre!=g){pattern=Engine.generate(b,k,s,g,n);refresh();}
        return pattern;
    }
    private void refresh(){summary.setText(Engine.GENRES[pattern.genre]+"  •  "+Engine.KEYS[pattern.key]+" "+Engine.SCALES[pattern.scale]+"  •  "+pattern.bpm+" BPM");for(int i=0;i<4;i++)lanes[i].setText(Engine.LANES[i]+"  ·  "+pattern.count(i)+" notes");}
    private void generate(boolean random){try{stop(false);if(random)seed.setText(Integer.toString(1+new Random().nextInt(999999)));pattern=null;current();setStatus("Four-bar idea generated.");}catch(Exception e){alert(e);}}
    private void stop(boolean message){playToken++;if(audio!=null){try{audio.stop();}catch(Exception ignored){}audio.release();audio=null;}if(message)setStatus("Playback stopped.");}
    private void preview(){try{stop(false);Engine.Pattern p=current();boolean[] b=enabled();if(!any(b))throw new IllegalArgumentException("Enable at least one part.");int token=playToken;setStatus("Rendering preview…");new Thread(()->{try{final int rate=24000;short[] pcm=Engine.render(p,b,rate);handler.post(()->{if(token!=playToken||isFinishing())return;try{audio=new AudioTrack.Builder().setAudioAttributes(new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA).setContentType(AudioAttributes.CONTENT_TYPE_MUSIC).build()).setAudioFormat(new AudioFormat.Builder().setSampleRate(rate).setChannelMask(AudioFormat.CHANNEL_OUT_MONO).setEncoding(AudioFormat.ENCODING_PCM_16BIT).build()).setTransferMode(AudioTrack.MODE_STATIC).setBufferSizeInBytes(pcm.length*2).build();if(audio.getState()!=AudioTrack.STATE_INITIALIZED)throw new IOException("Audio playback unavailable.");int written=audio.write(pcm,0,pcm.length);if(written!=pcm.length)throw new IOException("Incomplete preview buffer.");audio.play();setStatus("Playing four-bar preview.");handler.postDelayed(()->{if(playToken==token){stop(false);setStatus("Preview finished.");}},(long)(pcm.length*1000.0/rate+200));}catch(Exception ex){stop(false);alert(ex);}});}catch(Exception ex){handler.post(()->{if(token==playToken)alert(ex);});}},"FlynnPreview").start();}catch(Exception ex){alert(ex);}}
    private byte[] midi()throws IOException{boolean[] b=enabled();if(!any(b))throw new IllegalArgumentException("Enable at least one part.");return Engine.midi(current(),b);}
    private String fileName(){return "FlynnStudioAI-"+pattern.seed+"-"+Engine.KEYS[pattern.key].replace("#","s")+"-"+pattern.bpm+"bpm.mid";}
    private void saveMidi(){try{pendingMidi=midi();Intent i=new Intent(Intent.ACTION_CREATE_DOCUMENT);i.addCategory(Intent.CATEGORY_OPENABLE);i.setType("audio/midi");i.putExtra(Intent.EXTRA_TITLE,fileName());startActivityForResult(i,71);}catch(Exception e){alert(e);}}
    @Override protected void onActivityResult(int req,int result,Intent data){super.onActivityResult(req,result,data);if(req!=71)return;byte[] bytes=pendingMidi;pendingMidi=null;if(result!=RESULT_OK||data==null||bytes==null)return;try(OutputStream o=getContentResolver().openOutputStream(data.getData())){if(o==null)throw new IOException("Couldn't open the destination.");o.write(bytes);setStatus("MIDI saved. Ready to import into your DAW.");Toast.makeText(this,"MIDI saved",Toast.LENGTH_SHORT).show();}catch(Exception e){alert(e);}}
    private void shareMidi(){try{byte[] bytes=midi();try(FileOutputStream out=new FileOutputStream(new File(getCacheDir(),"handoff.mid"))){out.write(bytes);}Uri u=Uri.parse("content://com.inlikeflynn.studioai.handoff/handoff.mid");Intent i=new Intent(Intent.ACTION_SEND);i.setType("audio/midi");i.putExtra(Intent.EXTRA_STREAM,u);i.setClipData(ClipData.newUri(getContentResolver(),"Flynn Studio AI MIDI",u));i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);startActivity(Intent.createChooser(i,"Share MIDI to your desktop"));setStatus("Choose a sharing method for the MIDI file.");}catch(Exception e){alert(e);}}
    @Override protected void onStop(){stop(false);super.onStop();}
    @Override protected void onDestroy(){stop(false);super.onDestroy();}
}
