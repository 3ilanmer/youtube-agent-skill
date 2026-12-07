import math, colorsys
from PIL import Image, ImageDraw, ImageFilter, ImageFont
BG=(8,6,24)
def hue(h,a=255):
    r,g,b=colorsys.hsv_to_rgb(h%1,0.85,1); return (int(r*255),int(g*255),int(b*255),a)
def glow(size,fn,blur,boost=2):
    l=Image.new("RGBA",size,(0,0,0,0)); fn(ImageDraw.Draw(l))
    g=l.filter(ImageFilter.GaussianBlur(blur)); out=g
    for _ in range(boost-1): out=Image.alpha_composite(out,g)
    return Image.alpha_composite(out,l)
def bg(size,spots):
    im=Image.new("RGBA",size,BG+(255,)); v=Image.new("RGBA",size,(0,0,0,0)); d=ImageDraw.Draw(v)
    for (x,y,r,c) in spots: d.ellipse([x-r,y-r,x+r,y+r],fill=c)
    return Image.alpha_composite(im,v.filter(ImageFilter.GaussianBlur(min(size)/6)))
def ring(im,cx,cy,R,lw,gap_center,gap=40,h0=0.0,blur=None):
    def f(d):
        n=180
        for i in range(n):
            a0=i*360/n; a1=a0+360/n+0.6
            mid=(a0+a1)/2; dd=(mid-gap_center+180)%360-180
            if abs(dd)<gap/2: continue
            d.arc([cx-R,cy-R,cx+R,cy+R],a0,a1,fill=hue(h0+i/n),width=lw)
    return Image.alpha_composite(im,glow(im.size,f,blur or lw*1.5,3))
def ball(im,x,y,r,col,vx,vy,trail=8):
    def f(d):
        for t in range(trail,0,-1):
            tx=x-vx*t; ty=y-vy*t; a=int(150*(1-t/(trail+1))); rr=r*(1-t/(trail*2.2))
            d.ellipse([tx-rr,ty-rr,tx+rr,ty+rr],fill=col[:3]+(a,))
        d.ellipse([x-r,y-r,x+r,y+r],fill=col)
        d.ellipse([x-r*0.45-r*0.2,y-r*0.45-r*0.2,x-r*0.45+r*0.2,y-r*0.45+r*0.2],fill=(255,255,255,200))
    return Image.alpha_composite(im,glow(im.size,f,r*0.9,3))
PINK=(255,46,136,255);CYAN=(0,234,255,255);YEL=(255,220,0,255);LIME=(80,255,120,255);PURP=(150,90,255,255)
# AVATAR
S=800; A=bg((S,S),[(400,400,330,(120,40,255,120)),(560,250,180,(255,40,140,90))])
A=ring(A,400,400,300,26,-45,gap=46,h0=0.55)
A=ring(A,400,400,200,16,135,gap=50,h0=0.05)
A=ball(A,400,400,52,YEL,-7,9)
A=ball(A,330,250,30,CYAN,-6,-3,6)
A=ball(A,500,500,30,PINK,8,2,6)
A=ball(A,612,188,36,LIME,13,-13,7)   # escaping through outer gap
A.convert("RGB").save("/tmp/brand/avatar.png")
# BANNER
W,H=2048,1152
B=bg((W,H),[(1024,576,520,(110,40,255,110)),(300,300,300,(255,40,140,80)),(1750,850,320,(0,200,255,80))])
B=ring(B,230,330,270,14,20,gap=45,h0=0.9)
B=ring(B,1820,830,300,14,200,gap=45,h0=0.45)
B=ring(B,1780,230,140,10,250,gap=50,h0=0.15)
B=ring(B,250,930,160,10,70,gap=50,h0=0.65)
for (x,y,r,c,vx,vy) in [(200,300,26,CYAN,-6,5),(300,400,22,PINK,5,6),(470,190,26,YEL,10,-8),
                         (1830,820,30,PINK,-6,-6),(1720,930,24,LIME,5,7),(1650,780,26,YEL,-9,-6),
                         (1780,230,22,PURP,4,-6),(250,930,22,CYAN,-5,6)]:
    B=ball(B,x,y,r,c,vx,vy,6)
FB="/usr/share/fonts/opentype/inter/InterDisplay-Bold.otf"
f1=ImageFont.truetype(FB,170); f2=ImageFont.truetype(FB,40)
cx,cy=W/2,H/2
# gradient title
txt=Image.new("L",(W,H),0); ImageDraw.Draw(txt).text((cx,cy-30),"ORBIT BLISS",font=f1,fill=255,anchor="mm")
grad=Image.new("RGBA",(W,H)); gd=ImageDraw.Draw(grad)
for x in range(W): gd.line([(x,0),(x,H)],fill=hue(0.52+0.4*(x-W*0.25)/(W*0.5)))
title=Image.new("RGBA",(W,H),(0,0,0,0)); title.paste(grad,(0,0),txt)
B=Image.alpha_composite(B,title.filter(ImageFilter.GaussianBlur(22)))
B=Image.alpha_composite(B,title.filter(ImageFilter.GaussianBlur(8)))
B=Image.alpha_composite(B,title)
B=Image.alpha_composite(B,glow((W,H),lambda d:d.text((cx,cy+95),"ODDLY SATISFYING PHYSICS  •  NEW SHORTS DAILY",font=f2,fill=(255,255,255,255),anchor="mm"),6,2))
B.convert("RGB").save("/tmp/brand/banner.jpg",quality=92)
