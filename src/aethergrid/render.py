"""Deterministic 720p CPU scene, fixed 120-frame / 12fps contract."""
import hashlib
import os
import sys
import io
import json
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import zipfile
import zlib
from .domain import ContractError,validate_parameters,canonical,integer
from .science import draw

WIDTH,HEIGHT,FPS,FRAMES=1280,720,12,120
SCENE="pi-convergence-v1"
BG=(12,24,39); PANEL=(22,42,60); GRID=(45,70,90); TEAL=(85,220,196); GOLD=(255,191,94); WHITE=(231,241,247)
GLYPHS={
"X":["101","101","010","101","101"],
"0":["111","101","101","101","111"],"1":["010","110","010","010","111"],"2":["111","001","111","100","111"],"3":["111","001","111","001","111"],"4":["101","101","111","001","001"],"5":["111","100","111","001","111"],"6":["111","100","111","101","111"],"7":["111","001","010","010","010"],"8":["111","101","111","101","111"],"9":["111","101","111","001","111"],
"P":["110","101","110","100","100"],"I":["111","010","010","010","111"],"C":["111","100","100","100","111"],"O":["111","101","101","101","111"],"N":["101","111","111","111","101"],"V":["101","101","101","101","010"],"E":["111","100","110","100","111"],"R":["110","101","110","101","101"],"G":["111","100","101","101","111"],"S":["111","100","111","001","111"],"A":["010","101","111","101","101"],"M":["101","111","111","101","101"],"L":["100","100","100","100","111"],"T":["111","010","010","010","010"],"H":["101","101","111","101","101"],"F":["111","100","110","100","100"],"D":["110","101","101","101","110"],"U":["101","101","101","101","111"],".":["000","000","000","000","010"]," ":["000"]*5
}

class Canvas:
    def __init__(self):self.pixels=bytearray(bytes(BG)*(WIDTH*HEIGHT))
    def rect(self,x,y,w,h,color):
        x1=max(0,x);y1=max(0,y);x2=min(WIDTH,x+w);y2=min(HEIGHT,y+h)
        if x1>=x2 or y1>=y2:return
        row=bytes(color)*(x2-x1)
        for k in range(y1,y2):
            start=(k*WIDTH+x1)*3;self.pixels[start:start+len(row)]=row
    def line(self,x0,y0,x1,y1,color,thickness=3):
        dx=abs(x1-x0);dy=-abs(y1-y0);sx=1 if x0<x1 else -1;sy=1 if y0<y1 else -1;err=dx+dy
        while True:
            self.rect(x0,y0,thickness,thickness,color)
            if (x0,y0)==(x1,y1):break
            e=2*err
            if e>=dy:err+=dy;x0+=sx
            if e<=dx:err+=dx;y0+=sy
    def text(self,x,y,text,scale,color):
        for ch in text:
            for j,row in enumerate(GLYPHS[ch]):
                for i,pixel in enumerate(row):
                    if pixel=="1":self.rect(x+i*scale,y+j*scale,scale,scale,color)
            x+=4*scale
    def png(self):
        def chunk(tag,data):
            return struct.pack(">I",len(data))+tag+data+struct.pack(">I",zlib.crc32(tag+data)&0xffffffff)
        raw=b"".join(b"\0"+self.pixels[y*WIDTH*3:(y+1)*WIDTH*3] for y in range(HEIGHT))
        return b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",WIDTH,HEIGHT,8,2,0,0,0))+chunk(b"IDAT",zlib.compress(raw,6))+chunk(b"IEND",b"")

def frame(seed,index):
    integer(seed,0,2**64-1);integer(index,0,FRAMES-1)
    c=Canvas()
    c.text(48,35,"PI CONVERGENCE",7,WHITE)
    c.text(49,85,"INDEXED MONTE CARLO",3,TEAL)
    c.rect(48,130,570,510,PANEL);c.rect(640,130,590,510,PANEL)
    c.text(70,150,"SAMPLES",4,WHITE)
    c.text(664,150,"ESTIMATE",4,WHITE)
    origin_x,origin_y,extent=100,205,410
    c.rect(origin_x,origin_y,extent,extent,GRID)
    c.rect(origin_x+2,origin_y+2,extent-4,extent-4,BG)
    for x in range(0,extent,2):
        # integer quarter circle, visually independent of frame partition
        y=int((max(0,extent*extent-x*x))**.5)
        c.rect(origin_x+x,origin_y+extent-y,2,2,WHITE)
    n=(index+1)*16;hits=0;points=[]
    for i in range(n):
        u,v=draw(seed,i,0),draw(seed,i,1)
        inside=u*u+v*v<2**128;hits+=inside
        x=origin_x+min(extent-4,u*extent//2**64);y=origin_y+extent-4-min(extent-4,v*extent//2**64)
        c.rect(x,y,3,3,TEAL if inside else GOLD)
        if (i+1)%16==0:points.append((i//16,4*hits/(i+1)))
    for y in range(240,560,64):c.rect(680,y,500,1,GRID)
    target=240+int((4-3.141592653589793)*250)
    c.line(680,target,1180,target,GOLD,2)
    prev=None
    for i,value in points:
        pt=(680+i*500//119,240+int(max(0,min(1.6,4-value))*200))
        if prev:c.line(*prev,*pt,TEAL,3)
        prev=pt
    c.text(675,580,f"{4*hits/n:.4f}",6,TEAL)
    c.text(900,583,f"N {n}",4,WHITE)
    c.rect(48,662,1180,12,GRID);c.rect(48,662,1180*(index+1)//120,12,TEAL)
    c.text(48,688,f"FRAME {index+1:03d} OF 120",3,WHITE)
    # Binary index marker in a 16x16 pixel per bit strip, survives encoding.
    for bit in range(7):c.rect(1080+bit*19,680,16,16,WHITE if index&(1<<bit) else BG)
    return c.png()

def render_range(parameters):
    p=validate_parameters("render_frames",parameters)
    buf=io.BytesIO();records=[]
    with zipfile.ZipFile(buf,"w",compression=zipfile.ZIP_STORED) as z:
        def add(name,data):
            info=zipfile.ZipInfo(name,date_time=(1980,1,1,0,0,0));z.writestr(info,data)
        for i in range(p["start"],p["start"]+p["count"]):
            raw=frame(p["seed"],i)
            name=f"frame-{i:06d}.png"
            records.append({"index":i,"name":name,"digest":hashlib.sha256(raw).hexdigest(),"size":len(raw)})
            add(name,raw)
        add("manifest.json",canonical({"scene":SCENE,"seed":p["seed"],"start":p["start"],"count":p["count"],"width":WIDTH,"height":HEIGHT,"fps":FPS,"frames":records}))
    data=buf.getvalue()
    if len(data)>1048576:raise ContractError("frame range exceeds artifact budget")
    return data

def verified_frames(chunks,seed):
    frames={}
    for chunk in chunks:
        if len(chunk)>1048576:raise ContractError("oversized chunk")
        try:
            with zipfile.ZipFile(io.BytesIO(chunk)) as z:
                infos=z.infolist()
                if not 2<=len(infos)<=13 or len({i.filename for i in infos})!=len(infos) or any(i.compress_type!=zipfile.ZIP_STORED or i.file_size>1048576 for i in infos):
                    raise ContractError("unsafe frame archive")
                m=json.loads(z.read("manifest.json"))
                if m.get("scene")!=SCENE or m.get("seed")!=seed or (m.get("width"),m.get("height"),m.get("fps"))!=(WIDTH,HEIGHT,FPS):raise ContractError("foreign scene")
                p=validate_parameters("render_frames",{"seed":m["seed"],"start":m["start"],"count":m["count"]})
                entries=m["frames"]
                if len(entries)!=p["count"] or set(z.namelist())!={"manifest.json",*(f"frame-{i:06d}.png" for i in range(p["start"],p["start"]+p["count"]))}:raise ContractError("invalid coverage")
                for i,rec in zip(range(p["start"],p["start"]+p["count"]),entries):
                    name=f"frame-{i:06d}.png"
                    raw=z.read(name)
                    if i in frames or rec!={"index":i,"name":name,"digest":hashlib.sha256(raw).hexdigest(),"size":len(raw)} or raw!=frame(seed,i):
                        raise ContractError("invalid or duplicate frame")
                    frames[i]=raw
        except (KeyError,ValueError,TypeError,zipfile.BadZipFile) as exc:raise ContractError("invalid frame archive") from exc
    if set(frames)!=set(range(FRAMES)):raise ContractError("missing frames")
    return frames

def tool_paths():
    # The worker runner supplies locally resolved absolute paths in its clean
    # environment. No job input can specify an executable or a filter.
    ffmpeg=os.environ.get("AETHERGRID_LOCAL_FFMPEG") or shutil.which("ffmpeg")
    ffprobe=os.environ.get("AETHERGRID_LOCAL_FFPROBE") or shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:raise RuntimeError("install FFmpeg and ffprobe locally")
    return ffmpeg,ffprobe

def tool_options():
    if sys.platform!="linux" or "AETHERGRID_LOCAL_FFMPEG" not in os.environ:return {}
    # The fixed assembly child is single-threaded. Kill tool children if it dies.
    import ctypes
    libc=ctypes.CDLL(None,use_errno=True)
    parent=os.getpid()
    def parent_death():
        if libc.prctl(1,9,0,0,0)!=0 or os.getppid()!=parent:os._exit(3)
    return {"preexec_fn":parent_death}

def verify_video(video,seed):
    ffmpeg,ffprobe=tool_paths()
    probe=json.loads(subprocess.check_output([ffprobe,"-v","error","-count_frames","-select_streams","v:0","-show_streams","-show_format","-of","json",str(video)],timeout=120,**tool_options()))
    stream=probe["streams"][0]
    if (stream["codec_name"],stream["width"],stream["height"],int(stream["nb_read_frames"]))!=("h264",WIDTH,HEIGHT,FRAMES) or abs(float(probe["format"]["duration"])-FRAMES/FPS)>1/FPS:
        raise ContractError("video contract failed")
    # Independent decoded order oracle: read low-resolution strip of index markers.
    raw=subprocess.check_output([ffmpeg,"-nostdin","-v","error","-i",str(video),"-vf","crop=134:16:1080:680","-f","rawvideo","-pix_fmt","rgb24","pipe:1"],timeout=120,**tool_options())
    stride=134*16*3
    if len(raw)!=FRAMES*stride:raise ContractError("decoded frame count mismatch")
    for i in range(FRAMES):
        value=0
        for bit in range(7):
            pos=i*stride+(8*134+bit*19+8)*3
            if sum(raw[pos:pos+3])>400:value|=1<<bit
        if value!=i:raise ContractError("decoded frame order mismatch")
    return {"scene":SCENE,"seed":seed,"frames":FRAMES,"fps":FPS,"width":WIDTH,"height":HEIGHT,"codec":"h264","duration":float(probe["format"]["duration"]),"digest":hashlib.sha256(Path(video).read_bytes()).hexdigest()}

def assemble(chunks,seed,output):
    output=Path(output).resolve()
    if output.exists():raise FileExistsError("output exists")
    ffmpeg,_=tool_paths()
    frames=verified_frames(chunks,seed)
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="grid-render-",dir=output.parent) as tmp:
        root=Path(tmp)
        for i,raw in frames.items():(root/f"frame-{i:06d}.png").write_bytes(raw)
        video=root/"result.mp4"
        cmd=[ffmpeg,"-nostdin","-hide_banner","-loglevel","error","-protocol_whitelist","file,pipe","-framerate",str(FPS),"-start_number","0","-i","frame-%06d.png","-frames:v",str(FRAMES),"-c:v","libx264","-threads","2","-pix_fmt","yuv420p","-crf","18","-movflags","+faststart",str(video)]
        subprocess.run(cmd,cwd=root,check=True,timeout=120,stdout=subprocess.DEVNULL,stderr=None,**tool_options())
        report=verify_video(video,seed)
        with output.open("xb") as dest:
            with video.open("rb") as src:shutil.copyfileobj(src,dest)
        return report
