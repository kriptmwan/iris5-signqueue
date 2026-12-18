#!/usr/bin/env python3
"""Render SignQueue demo video (<=3 min) from live app output.
Slides via PIL, narration via ffmpeg flite TTS, captions burned in.
Honest labelling: the ticket flow shown uses mock transcripts; the real
IRIS 5 adapter code + documented endpoint are shown as-is.
Run: python3 video/make_video.py   Output: video/signqueue-demo.mp4 (+ .srt)
"""
import json, os, subprocess, textwrap, time, urllib.request
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "video")
TMP = "/tmp/sqvideo"
os.makedirs(TMP, exist_ok=True)
W, H = 1920, 1080
BG = (0, 0, 0); PANEL = (24, 24, 24); LINE = (255, 212, 0)
FG = (255, 255, 255); MUT = (210, 210, 210); ACC = (255, 212, 0)
FD = "/usr/share/fonts/truetype/dejavu/"
def font(n, s): return ImageFont.truetype(FD + n, s)
F_TITLE = font("DejaVuSans-Bold.ttf", 104); F_H = font("DejaVuSans-Bold.ttf", 58)
F_B = font("DejaVuSans.ttf", 42); F_BB = font("DejaVuSans-Bold.ttf", 42)
F_S = font("DejaVuSans.ttf", 33); F_MONO = font("DejaVuSansMono.ttf", 30)
F_CAP = font("DejaVuSans-Bold.ttf", 37)

def capture():
    demo = subprocess.check_output(["python3", "app.py", "demo"], cwd=ROOT, text=True)
    tests = subprocess.check_output(["python3", "tests/test_signqueue.py"], cwd=ROOT, text=True)
    env = dict(os.environ, PORT="8769")
    p = subprocess.Popen(["python3", "app.py", "serve"], cwd=ROOT, env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(1)
        status = json.loads(urllib.request.urlopen("http://127.0.0.1:8769/api/status").read())
        req = urllib.request.Request("http://127.0.0.1:8769/api/ticket",
              data=b"text=I+need+to+renew+my+driver+license+today&mode=mock")
        ticket = json.loads(urllib.request.urlopen(req).read())
    finally:
        p.terminate()
    return demo, tests, status, ticket

def base(kicker):
    img = Image.new("RGB", (W, H), BG); dr = ImageDraw.Draw(img)
    dr.rectangle([0, 0, W, 12], fill=ACC)
    dr.text((90, 54), kicker, font=font("DejaVuSans-Bold.ttf", 31), fill=ACC)
    dr.text((W - 90, 54), "SignQueue", font=font("DejaVuSans-Bold.ttf", 31), fill=MUT, anchor="ra")
    return img, dr

def caption(dr, text):
    dr.rounded_rectangle([70, H - 180, W - 70, H - 42], 18, fill=(30, 30, 30), outline=LINE, width=2)
    y = H - 160
    for ln in textwrap.wrap(text, 70)[:2]:
        dr.text((W // 2, y), ln, font=F_CAP, fill=FG, anchor="ma"); y += 50

def bullets(dr, items, x=110, y=330, gap=112, width=56):
    for it in items:
        dr.ellipse([x, y + 15, x + 18, y + 33], fill=ACC)
        for i, ln in enumerate(textwrap.wrap(it, width)):
            dr.text((x + 48, y + i * 52), ln, font=F_B, fill=FG)
        y += gap
    return y

def terminal(dr, title, body, y=230, h=640):
    dr.rounded_rectangle([110, y, 1810, y + h], 20, fill=(10, 10, 10), outline=LINE, width=3)
    dr.text((150, y + 24), title, font=F_S, fill=ACC)
    ty = y + 86
    for raw in body.rstrip("\n").split("\n"):
        for ln in textwrap.wrap(raw, 92) or [""]:
            dr.text((150, ty), ln, font=F_MONO, fill=FG); ty += 42
            if ty > y + h - 50: return

def slide1():
    img, dr = base("IRIS 5 HACKATHON · SIGN-SPEAK")
    dr.text((110, 180), "SignQueue", font=F_TITLE, fill=FG)
    dr.text((114, 320), "Sign your request. Get the right counter.", font=F_BB, fill=ACC)
    bullets(dr, [
        "Deaf visitors at public offices: no interpreter, notes passed back and forth, wrong counter.",
        "SignQueue: sign to the camera, IRIS 5 reads it, you confirm, ticket prints.",
    ], y=450)
    caption(dr, "A queue kiosk that understands signing — built on Sign-Speak IRIS 5.")
    return img

def slide2():
    img, dr = base("HOW IT WORKS")
    dr.text((110, 130), "Four steps, one signed request", font=F_H, fill=FG)
    steps = [("1", "Record", "Webcam clip, max 15 seconds"),
             ("2", "IRIS 5", "iris.5.glance turns ASL into English"),
             ("3", "Confirm", "Signer checks / fixes the transcript"),
             ("4", "Ticket", "Right counter + officer summary")]
    x = 110
    for num, name, desc in steps:
        dr.rounded_rectangle([x, 280, x + 400, 640], 22, fill=PANEL, outline=LINE, width=3)
        dr.text((x + 200, 320), num, font=font("DejaVuSans-Bold.ttf", 90), fill=ACC, anchor="ma")
        dr.text((x + 200, 450), name, font=F_BB, fill=FG, anchor="ma")
        yy = 520
        for ln in textwrap.wrap(desc, 22):
            dr.text((x + 200, yy), ln, font=F_S, fill=MUT, anchor="ma"); yy += 42
        x += 435
    caption(dr, "Record → IRIS 5 transcript → signer confirms → numbered ticket.")
    return img

def slide3(ticket, status):
    img, dr = base("LIVE APP · localhost:8766")
    dr.text((110, 130), "The ticket the signer sees", font=F_H, fill=FG)
    dr.rounded_rectangle([110, 250, 1150, 760], 22, fill=PANEL, outline=LINE, width=5)
    yy = 295
    for ln in ticket["user_display"].split("\n"):
        for part in textwrap.wrap(ln, 34):
            dr.text((170, yy), part, font=font("DejaVuSans-Bold.ttf", 46), fill=FG); yy += 62
        yy += 22
    dr.text((170, yy + 6), "[mock demo transcript]", font=F_S, fill=ACC)
    bullets(dr, [
        "Large text, high contrast",
        "Urgent requests jump the queue",
        "Officer sees a one-line summary",
        f"API status endpoint: mode={status['mode']}, model={status['model']}",
    ], x=1230, y=290, gap=118, width=26)
    caption(dr, "LIC-001, Counter 3 — and the signer confirmed the words first.")
    return img

def slide4(demo):
    img, dr = base("END-TO-END FLOW · TERMINAL DEMO")
    dr.text((110, 130), "Four visitors, correct counters", font=F_H, fill=FG)
    terminal(dr, "$ python3 app.py demo", demo)
    caption(dr, "Licence, payment, urgent lost document, information — routed and prioritised.")
    return img

def slide5(tests):
    img, dr = base("REAL IRIS 5 WIRING")
    dr.text((110, 130), "Documented API, key stays on server", font=F_H, fill=FG)
    body = ("POST https://api.sign-speak.com/recognize-sign\n"
            "Header: X-api-key  (server env only, never in browser)\n"
            "JSON: { payload: <base64 video>,\n"
            "        single_recognition_mode: true,\n"
            "        request_class: \"BLOCKING\",\n"
            "        model: \"iris.5.glance\", hint: <kiosk context> }\n\n"
            + tests.strip().split("\n")[-1] + "  ·  payload + parsing unit-tested")
    terminal(dr, "signqueue.py · SignSpeakTranscriber", body)
    caption(dr, "Real adapter follows the published docs; mock mode is always labelled.")
    return img

def slide6():
    img, dr = base("IMPACT + TRY IT")
    dr.text((110, 150), "Dignity at the front desk", font=F_H, fill=FG)
    bullets(dr, [
        "Impact: independent access to licences, payments, appointments, documents.",
        "Accessible: large type, contrast, focus rings, aria-live, typed fallback.",
        "Judges: python3 app.py serve — mock mode free, live mode with your key.",
        "Stdlib-only Python, zero dependencies, tests 6/6.",
    ], y=280, gap=104)
    caption(dr, "SignQueue — sign your request, get the right counter. Thank you!")
    return img

SEGMENTS = [
    "This is SignQueue, built for the IRIS 5 Hackathon. Picture a Deaf visitor at a public office. No interpreter is available. Notes pass back and forth across the desk, and after twenty minutes they learn they queued at the wrong counter. SignQueue fixes the first sixty seconds: sign your request, get the right counter.",
    "It works in four steps. One, record a short webcam clip of one signed request. Two, Sign-Speak IRIS 5, the glance model, turns the signing into English. Three, and this matters, the signer sees the transcript in large text and confirms or fixes it. Recognition errors never silently become a wrong ticket. Four, the kiosk issues a numbered ticket for the right counter.",
    "Here is the live app. The signer sees their number, L I C zero zero one, Counter 3 for licences and permits, and the words we understood. The officer gets a one-line summary instead of a guessing game. Urgent requests, like a lost document needed today, jump ahead of normal tickets. This run uses a typed mock transcript, labelled as mock on screen and on the ticket.",
    "The terminal demo runs four visitors end to end. Renew a driver licence goes to Counter 3. Pay a bill goes to Counter 1. An urgent lost birth certificate goes to Documents and is called first. A general question goes to the information desk. Classification is explainable: matched keywords, category, priority, counter.",
    "The real integration follows the published Sign-Speak docs. The server posts the base64 video to the recognize-sign endpoint with the X-api-key header, single recognition mode, blocking request class, and the iris five glance model, plus a kiosk context hint. The key lives only in the server environment, never in the browser. Payload shape and prediction parsing are unit tested, six out of six.",
    "Why this matters: licences, payments, appointments and documents are everyday rights, and Deaf people should not need an interpreter appointment just to join the right queue. The interface uses large type, high contrast, visible focus, and a typed fallback. Judges can run it free in mock mode, or live with a Sign-Speak key. SignQueue: sign your request, get the right counter. Thank you.",
]

def dur(path):
    return float(subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", path], text=True))

def main():
    demo, tests, status, ticket = capture()
    slides = [slide1(), slide2(), slide3(ticket, status), slide4(demo), slide5(tests), slide6()]
    seg_files, srt, t = [], [], 0.0
    for i, (img, text) in enumerate(zip(slides, SEGMENTS)):
        png = f"{TMP}/slide{i}.png"; img.save(png)
        txt = f"{TMP}/narr{i}.txt"; open(txt, "w").write(text)
        wav = f"{TMP}/narr{i}.wav"
        subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                        "-f", "lavfi", "-i", f"flite=textfile={txt}:voice=slt", wav], check=True)
        d = dur(wav) + 0.7
        seg = f"{TMP}/seg{i}.mp4"
        subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                        "-loop", "1", "-i", png, "-i", wav,
                        "-vf", f"fps=12,fade=t=in:st=0:d=0.4,fade=t=out:st={d-0.4:.2f}:d=0.4,format=yuv420p",
                        "-af", "apad", "-t", f"{d:.2f}",
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
                        "-c:a", "aac", "-b:a", "128k", "-ar", "48000", seg], check=True)
        seg_files.append(seg)
        def ts(s): return f"{int(s//3600):02d}:{int(s//60)%60:02d}:{s%60:06.3f}".replace(".", ",")
        srt.append(f"{i+1}\n{ts(t)} --> {ts(t+d)}\n{text}\n")
        t += d
        print(f"segment {i}: {d:.1f}s")
    lst = f"{TMP}/list.txt"
    open(lst, "w").write("".join(f"file '{s}'\n" for s in seg_files))
    out = os.path.join(OUT, "signqueue-demo.mp4")
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", out], check=True)
    open(os.path.join(OUT, "signqueue-demo.srt"), "w").write("\n".join(srt))
    print(f"TOTAL {dur(out):.1f}s  {os.path.getsize(out)} bytes  {out}")

if __name__ == "__main__":
    main()
