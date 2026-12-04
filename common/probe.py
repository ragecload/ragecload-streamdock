import hid, io, time, sys
from PIL import Image, ImageDraw, ImageFont

d = hid.device(); d.open(0x5548, 0x6670)
PRE = b"CRT\x00\x00"
def send(b): d.write(b"\x00" + (b + bytes(512))[:512])
def jpeg(text, color):
    im = Image.new("RGB", (85, 85), color)
    dr = ImageDraw.Draw(im)
    f = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 40)
    dr.text((42, 42), text, fill="white", font=f, anchor="mm")
    im = im.rotate(90)
    buf = io.BytesIO(); im.save(buf, "JPEG", quality=90); return buf.getvalue()

send(PRE + b"DIS"); send(PRE + b"LIG\x00\x00\x00\x00")
send(PRE + b"LIG\x00\x00" + bytes([70]))
send(PRE + b"CLE\x00\x00\x00\xff")
for k in range(1, 19):
    data = jpeg(str(k), (40 + k * 10, 60, 160))
    send(PRE + b"BAT\x00\x00" + bytes([len(data) >> 8, len(data) & 255, k]))
    for i in range(0, len(data), 512): send(data[i:i+512])
send(PRE + b"STP")
print("images sent; press keys for", sys.argv[1] if len(sys.argv) > 1 else 20, "s", flush=True)
end = time.time() + float(sys.argv[1] if len(sys.argv) > 1 else 20)
d.set_nonblocking(True)
while time.time() < end:
    r = d.read(512)
    if r: print(bytes(r[:16]), list(r[:16]), flush=True)
    else: time.sleep(0.01)
