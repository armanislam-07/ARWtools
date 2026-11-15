from pathlib import Path
from PIL import Image, ImageFilter, ImageDraw, ImageCms
import numpy as np
out=Path('outputs'); lutdir=out/'luts';lutdir.mkdir(exist_ok=True)
im=Image.open(out/'00_neutral.png').convert('RGB')
profile=ImageCms.ImageCmsProfile(ImageCms.createProfile('sRGB')).tobytes()
def grade(rgb,style):
 x=np.asarray(rgb);y=x@np.array([.2126,.7152,.0722]);sh=(1-y)**2;hi=y**2
 if style=='warm':
  x=(x-.5)*1.08+.5;x=y[...,None]+(x-y[...,None])*1.06;x+=np.stack([.045*hi+.012,-.005*hi,-.045*hi-.012],-1)
 elif style=='cool':
  x=(x-.5)*1.07+.5;x=y[...,None]+(x-y[...,None])*.86;x+=np.stack([-.022*sh,-.003*sh,.04*sh],-1)
 elif style=='cinematic':
  x=(x-.5)*1.13+.5;x=y[...,None]+(x-y[...,None])*.85;x+=np.stack([-.035*sh+.04*hi,.012*sh+.006*hi,.045*sh-.035*hi],-1)
 elif style=='faded':
  x=.045+.92*x;x=y[...,None]+(x-y[...,None])*.78;x+=np.stack([.025*hi+.012,.006*hi,.022*sh-.025*hi],-1)
 elif style=='bw':
  y=x@np.array([.28,.58,.14]);y=np.clip((y-.5)*1.22+.5,0,1);x=np.stack([y,y,y],-1)
 return np.clip(x,0,1)
styles=[('01_warm_golden','Warm golden','warm'),('02_cool_editorial','Cool editorial','cool'),('03_teal_amber','Teal & amber','cinematic'),('04_faded_film','Faded film','faded'),('05_black_white','Black & white','bw')]
for filename,label,style in styles:
 n=33;grid=np.array([[r/(n-1),g/(n-1),b/(n-1)] for b in range(n) for g in range(n) for r in range(n)])
 table=grade(grid,style)
 with open(lutdir/(filename+'.cube'),'w') as f:
  f.write(f'TITLE "{label}"\nLUT_3D_SIZE {n}\nDOMAIN_MIN 0 0 0\nDOMAIN_MAX 1 1 1\n')
  np.savetxt(f,table,fmt='%.7f')
 lut=ImageFilter.Color3DLUT(n,table.ravel().tolist())
 im.filter(lut).save(out/(filename+'.png'),icc_profile=profile)
im.save(out/'00_neutral.png',icc_profile=profile)
items=[('00_neutral','Neutral RAW base')]+[(a,b) for a,b,c in styles]
w,h=420,630;sheet=Image.new('RGB',(3*w,2*(h+48)),(22,22,22));d=ImageDraw.Draw(sheet)
for i,(filename,label) in enumerate(items):
 pic=Image.open(out/(filename+'.png'));pic.thumbnail((w,h));x=(i%3)*w;y=(i//3)*(h+48);sheet.paste(pic,(x+(w-pic.width)//2,y));d.text((x+16,y+h+14),label,fill='white',font_size=20)
sheet.save(out/'comparison.png',icc_profile=profile)
(out/'README.txt').write_text('Source: _DSC7700.ARW. No generative AI or content edits. Full-resolution Sony ARW2 decode, bilinear demosaic, camera white balance, approximate RX100 VII color transform, +0.58 EV development exposure, native 5472x3648 crop, and camera orientation. Outputs: 3648x5472 sRGB 8-bit PNG. Five custom 33x33x33 color LUTs applied identically to the neutral base. Cube files included for reproducibility; intended for this developed sRGB base, not log footage. No retouching, object changes, added grain, sharpening, or lens correction. Comparison is reduced resolution. Original ARW is unchanged.\n')
print('Exported',len(list(out.glob('*.png'))),'PNGs at',im.size)
