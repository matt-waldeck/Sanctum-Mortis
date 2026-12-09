import numpy as np, wave, math
from pathlib import Path
OUT=Path('static/audio'); OUT.mkdir(parents=True, exist_ok=True)
SR=22050
rng=np.random.default_rng(314159)

def write(name, x):
    x=np.asarray(x, dtype=np.float64)
    if x.ndim==1: x=np.stack([x,x],axis=1)
    peak=max(1e-9, float(np.max(np.abs(x))))
    x=np.tanh(x*0.92/peak)*0.92
    pcm=(x*32767).astype('<i2')
    with wave.open(str(OUT/(name+'.wav')),'wb') as f:
        f.setnchannels(2); f.setsampwidth(2); f.setframerate(SR); f.writeframes(pcm.tobytes())

def mix(*parts):
    n=max(map(len,parts)); out=np.zeros(n)
    for p in parts: out[:len(p)]+=p
    return out

def tone(freq, dur, amp=1, decay=None, phase=0):
    n=int(dur*SR); t=np.arange(n)/SR
    e=np.exp(-t/decay) if decay else np.clip(np.minimum(t/.02,(dur-t)/.15),0,1)
    return amp*e*np.sin(2*np.pi*freq*t+phase)

def sweep(f0,f1,dur,amp=1,decay=.4, noise_amt=0):
    n=int(dur*SR); t=np.arange(n)/SR
    k=math.log(f1/f0)/max(dur,1e-4)
    phase=2*np.pi*f0*(np.exp(k*t)-1)/k if abs(k)>1e-7 else 2*np.pi*f0*t
    sig=np.sin(phase)*np.exp(-t/decay)
    if noise_amt:
        sig += rng.normal(0,1,n)*np.exp(-t/(decay*.55))*noise_amt
    return amp*sig

def bell(freq,dur,amp=.2,decay=2.0):
    n=int(dur*SR); t=np.arange(n)/SR; e=np.exp(-t/decay)
    return amp*e*(np.sin(2*np.pi*freq*t)+.48*np.sin(2*np.pi*freq*2.01*t+.2)+.18*np.sin(2*np.pi*freq*3.97*t+.7))

def add_at(dst, src, at):
    i=int(at*SR); j=min(len(dst),i+len(src))
    if 0<=i<len(dst): dst[i:j]+=src[:j-i]

def synth_music(name, battle=False, length=32):
    n=int(length*SR); t=np.arange(n)/SR; left=np.zeros(n); right=np.zeros(n)
    chords=[(73.42,87.31,110.0,146.83),(58.27,73.42,87.31,116.54),(49.0,58.27,73.42,98.0),(55.0,65.41,82.41,110.0)]
    for bar,chord in enumerate(chords):
        start=bar*8; mask=(t>=start)&(t<(bar+1)*8); tt=t[mask]-start
        fade=np.minimum(1,tt/1.7)*np.minimum(1,(8-tt)/1.7)
        pad=np.zeros(mask.sum())
        for j,f in enumerate(chord):
            lfo=1+.004*np.sin(2*np.pi*(.13+j*.025)*tt+j)
            pad+=(.18/(j+1)**.45)*np.sin(2*np.pi*f*tt*lfo+j*.4)
            pad+=(.055/(j+1))*np.sin(2*np.pi*f*2.005*tt+j)
        pad+=.12*np.sin(2*np.pi*(chord[0]/2)*tt)
        pad*=fade*(.72 if battle else .95)
        left[mask]+=pad; right[mask]+=np.roll(pad,int(.013*SR))
        choir_f=chord[2]*2
        choir=np.sin(2*np.pi*choir_f*tt+.12*np.sin(2*np.pi*.18*tt))+.32*np.sin(2*np.pi*choir_f*1.498*tt+.7)
        choir*=fade*(.085 if battle else .11)
        left[mask]+=choir; right[mask]+=np.roll(choir,int(.021*SR))
        add_at(left,bell(chord[1]*2,5.2,.12 if battle else .16,2.4),start+1.0)
        add_at(right,bell(chord[1]*2.004,5.2,.11 if battle else .15,2.4),start+1.0)
    for bar in range(4):
        start=bar*8
        if battle:
            for beat in range(10):
                at=start+beat*.8
                if at>=length-.8: continue
                dur=.52; nn=int(dur*SR); tt=np.arange(nn)/SR
                pitch=55*np.exp(-tt*4.2)
                kick=np.sin(2*np.pi*pitch*tt)*np.exp(-tt*7)
                noise=rng.normal(0,1,nn)*np.exp(-tt*19)*.18
                drum=(kick*.33+noise)*.9
                add_at(left,drum,at); add_at(right,drum*.94,at+.012)
            for beat in [2,6]:
                at=start+beat*.8
                if at<length-1:
                    cl=bell(174.61,1.4,.10,.55)
                    add_at(left,cl,at); add_at(right,cl*.8,at+.03)
        else:
            at=start+5.0
            if at<length-1:
                cl=bell(110,2.7,.095,1.2)
                add_at(left,cl,at); add_at(right,cl*.85,at+.04)
    noise=rng.normal(0,1,n); filt=np.empty(n); prev=0.0
    for i,v in enumerate(noise):
        prev+=.035*(v-prev); filt[i]=prev
    texture=filt*(.018 if battle else .024)*(0.5+0.5*np.sin(2*np.pi*t/length))
    left+=texture; right+=np.roll(texture,int(.04*SR))
    xf=int(.08*SR); blend=np.linspace(0,1,xf)
    left[-xf:]=left[-xf:]*(1-blend)+left[:xf]*blend
    right[-xf:]=right[-xf:]*(1-blend)+right[:xf]*blend
    write(name,np.stack([left,right],axis=1))

synth_music('music_sanctum',False,32); synth_music('music_battle',True,32)

def stinger(name,victory=True):
    n=int(8*SR); x=np.zeros(n); y=np.zeros(n)
    if victory:
        for i,f in enumerate([146.83,174.61,220.0,293.66]):
            at=.25+i*.72; add_at(x,bell(f,5.5,.20,2.4),at); add_at(y,bell(f*1.003,5.5,.19,2.5),at+.025)
        add_at(x,sweep(55,38,3.4,.48,1.7,.35),0); add_at(y,sweep(54,37,3.5,.46,1.8,.34),0)
        add_at(x,bell(73.42,6,.16,3),2.5); add_at(y,bell(73.5,6,.15,3),2.54)
    else:
        add_at(x,sweep(115,32,5.5,.8,3.5,.65),0); add_at(y,sweep(112,30,5.7,.78,3.7,.62),0)
        for f,at in [(58.27,.5),(43.65,2.2),(36.71,4.0)]:
            add_at(x,bell(f,4,.18,2.3),at); add_at(y,bell(f*.997,4,.17,2.4),at+.03)
        add_at(x,tone(27.5,4.5,.25,decay=2.5),2); add_at(y,tone(27.4,4.5,.24,decay=2.5),2.03)
    fade=np.ones(n); fade[:int(.04*SR)]=np.linspace(0,1,int(.04*SR)); fade[-int(.5*SR):]=np.linspace(1,0,int(.5*SR))
    write(name,np.stack([x*fade,y*fade],axis=1))
stinger('music_victory',True); stinger('music_defeat',False)

# dark brass / stone interface
n=int(.12*SR); t=np.arange(n)/SR
write('sfx_ui_click',mix(.22*np.sin(2*np.pi*(720-250*t)*t)*np.exp(-t*34),rng.normal(0,.025,n)*np.exp(-t*55)))
write('sfx_ui_confirm',mix(bell(523.25,.42,.25,.16),bell(783.99,.5,.18,.22)))
write('sfx_ui_error',sweep(240,125,.32,.34,.22,.08))
# weapon and battlefield palette
n=int(.42*SR); t=np.arange(n)/SR; noise=rng.normal(0,1,n)
write('sfx_tower_shot',mix(noise*np.exp(-t*52)*.55,sweep(115,48,.42,.48,.12,.18)))
write('sfx_tower_beam',mix(sweep(180,720,.25,.16,.32),sweep(980,155,.47,.34,.24,.16),.10*np.sin(2*np.pi*62*t)*np.exp(-t*8)))
n=int(.82*SR); t=np.arange(n)/SR; noise=rng.normal(0,1,n); low=np.convolve(noise,np.ones(90)/90,mode='same')
write('sfx_tower_flame',mix(low*.55*np.exp(-t*3.6),noise*.10*np.exp(-t*4.4),sweep(90,42,.45,.25,.25)))
n=int(.65*SR); x=np.zeros(n)
for at,f in [(0,1500),(.09,920),(.20,1850),(.33,680)]: add_at(x,sweep(f,f*.34,.22,.23,.075,.45),at)
write('sfx_tower_chain',x)
write('sfx_tower_mortar',mix(sweep(74,34,.34,.72,.22,.55),sweep(540,150,.68,.14,.54,.08)))
n=int(1.7*SR); t=np.arange(n)/SR; noise=rng.normal(0,1,n); rumble=np.convolve(noise,np.ones(180)/180,mode='same')
write('sfx_explosion',mix(noise*.29*np.exp(-t*3.6),rumble*.95*np.exp(-t*1.9),sweep(82,25,1.65,.66,1.05,.45)))
n=int(2.5*SR); t=np.arange(n)/SR; noise=rng.normal(0,1,n); low=np.convolve(noise,np.ones(240)/240,mode='same')
write('sfx_orbital_strike',mix(sweep(42,24,2.5,.95,1.9,.5),noise*.34*np.exp(-t*2.7),low*.9*np.exp(-t*1.0)))
write('sfx_enemy_die',mix(sweep(520,95,.7,.30,.36,.18),bell(185,.8,.12,.30)))
write('sfx_boss_die',mix(sweep(190,28,1.75,.58,1.1,.38),bell(55,1.8,.22,.8)))
write('sfx_enemy_leak',mix(sweep(88,36,.85,.55,.56,.2),bell(73.4,1.0,.11,.5)))
write('sfx_tower_break',mix(sweep(280,48,.7,.50,.25,.25),bell(110,.9,.18,.45)))
write('sfx_tower_repair',mix(bell(392,.8,.18,.38),bell(587.3,.9,.16,.5),sweep(160,310,.4,.12,.25)))
write('sfx_citadel_hit',mix(sweep(64,30,.85,.8,.55,.45),bell(82.4,1.0,.12,.5)))
write('sfx_citadel_fall',mix(sweep(95,22,2.5,1.0,1.65,.65),bell(43.65,2.8,.22,1.6)))
write('sfx_strike_mark',mix(sweep(340,880,.5,.13,.42),bell(880,1.2,.12,.7)))
print('Generated',len(list(OUT.glob('*.wav'))),'assets')
for p in sorted(OUT.glob('*.wav')): print(p.name, round(p.stat().st_size/1024),'KB')
