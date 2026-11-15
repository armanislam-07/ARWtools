from pathlib import Path
import numpy as np
from PIL import Image, ImageCms, ImageDraw, ImageFont
out=Path('outputs'); out.mkdir(exist_ok=True)
b=Path('_DSC7700.ARW').read_bytes()
# Sony ARW2: two interleaved 16-sample blocks per 32-pixel group.
blocks=np.frombuffer(b,dtype=np.uint8,offset=503808,count=5504*3672).reshape(3672,172,2,16)
bits=np.unpackbits(blocks,axis=-1,bitorder='little')
def field(start,n):return (bits[...,start:start+n].astype(np.uint16)*(1<<np.arange(n,dtype=np.uint16))).sum(-1).astype(np.int32)
hi,lo,ih,il=field(0,11),field(11,11),field(22,4),field(26,4)
shift=np.zeros_like(hi)
for s in range(4):shift+=(hi-lo >= (128<<s))
a=np.empty((*hi.shape,16),np.int32); cursor=np.zeros_like(hi)
vals=np.stack([field(30+7*k,7) for k in range(14)],axis=-1)
for i in range(16):
 v=np.take_along_axis(vals,np.minimum(cursor,13)[...,None],axis=-1)[...,0]
 v=np.minimum((v<<shift)+lo,hi)
 a[...,i]=np.where(i==ih,hi,np.where(i==il,lo,v));cursor+=((i!=ih)&(i!=il))
raw=a.transpose(0,1,3,2).reshape(3672,5504)*2
curve=np.zeros(4096,np.float32);ends=[0,2000,2600,3225,3525,4095]
for k in range(5):
 for j in range(ends[k]+1,ends[k+1]+1):curve[j]=curve[j-1]+(1<<k)
raw=np.maximum(curve[np.clip(raw,0,4095)]-800,0)/15580
# Bilinear demosaic, camera white balance, native crop, and EXIF orientation.
rgb=np.zeros((*raw.shape,3),np.float32)
for c,(yy,xx),gain in [(0,(0,0),2668/1024),(2,(1,1),1432/1024)]:
 v=np.zeros_like(raw);m=np.zeros_like(raw);v[yy::2,xx::2]=raw[yy::2,xx::2];m[yy::2,xx::2]=1
 p=np.pad(v,1,mode='edge');q=np.pad(m,1,mode='edge');num=np.zeros_like(v);den=np.zeros_like(v)
 for y in range(3):
  for x in range(3):
   w=(2 if y==1 else 1)*(2 if x==1 else 1);num+=w*p[y:y+3672,x:x+5504];den+=w*q[y:y+3672,x:x+5504]
 rgb[...,c]=num/np.maximum(den,1)*gain
v=raw.copy();v[0::2,0::2]=0;v[1::2,1::2]=0
p=np.pad(v,1,mode='edge');g=(p[:-2,1:-1]+p[2:,1:-1]+p[1:-1,:-2]+p[1:-1,2:])/4
mask=np.indices(raw.shape).sum(0)%2==1;rgb[...,1]=np.where(mask,raw,g)
# Approximate camera-to-sRGB matrix for RX100 VII, followed by sRGB transfer.
xyz_to_cam=np.array([[.7325,-.2321,-.0596],[-.3494,1.1699,.1838],[-.0455,.1096,.6046]])
srgb_to_xyz=np.array([[.4124564,.3575761,.1804375],[.2126729,.7151522,.072175],[.0193339,.119192,.9503041]])
mat=xyz_to_cam@srgb_to_xyz;mat=mat/mat.sum(1)[:,None]
rgb=rgb@np.linalg.inv(mat).T
rgb=np.clip(rgb*1.5,0,1);rgb=np.where(rgb<=.0031308,rgb*12.92,1.055*rgb**(1/2.4)-.055)
rgb=np.rot90(rgb[12:3660,12:5484],k=3)
Image.fromarray(np.uint8(np.clip(rgb,0,1)*255)).save(out/'00_neutral.png')
