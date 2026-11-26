"""Self-hosted CAPTCHA (no external service; works on an offline LAN).

A distorted 5-character image is drawn on the server. The answer is never sent to the
browser: the signed token holds only a salted hash, expires in 5 minutes and can be used
once (its nonce is recorded in login_attempts).
"""
import base64
import hashlib
import io
import random
import secrets
import uuid
from datetime import timedelta
import jwt
from fastapi import HTTPException
from sqlalchemy import select
from app.core.config import settings
from app.core.security import digest
from app.db.base import utcnow
from app.models import LoginAttempt

ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I/L


def _hash(nonce, answer):
    return hashlib.sha256(f"{nonce}:{answer.strip().upper()}".encode()).hexdigest()


def _image(text):
    from PIL import Image, ImageDraw, ImageFont, ImageFilter
    rnd = random.Random(secrets.randbits(64))
    width, height = 190, 64
    img = Image.new("RGB", (width, height), (246, 248, 252))
    draw = ImageDraw.Draw(img)
    for _ in range(6):
        draw.line([(rnd.randint(0, width), rnd.randint(0, height)), (rnd.randint(0, width), rnd.randint(0, height))],
                  fill=(rnd.randint(120, 190), rnd.randint(120, 190), rnd.randint(150, 210)), width=2)
    try:
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", 34)
    except OSError:
        try:
            font = ImageFont.truetype("arialbd.ttf", 34)
        except OSError:
            font = ImageFont.load_default()
    x = 12
    for ch in text:
        glyph = Image.new("RGBA", (44, 56), (0, 0, 0, 0))
        ImageDraw.Draw(glyph).text((6, 4), ch, font=font, fill=(rnd.randint(10, 60), rnd.randint(30, 80), rnd.randint(90, 150)))
        glyph = glyph.rotate(rnd.randint(-25, 25), resample=Image.BICUBIC, expand=False)
        img.paste(glyph, (x, rnd.randint(0, 8)), glyph)
        x += 34
    for _ in range(220):
        draw.point((rnd.randint(0, width - 1), rnd.randint(0, height - 1)), fill=(rnd.randint(90, 200),) * 3)
    img = img.filter(ImageFilter.SMOOTH)
    out = io.BytesIO()
    img.save(out, format="PNG")
    return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode()


def new():
    text = "".join(secrets.choice(ALPHABET) for _ in range(5))
    nonce = uuid.uuid4().hex
    token = jwt.encode({"n": nonce, "h": _hash(nonce, text), "p": "captcha", "exp": utcnow() + timedelta(minutes=5)},
                       settings().jwt_secret, algorithm="HS256")
    return {"token": token, "image": _image(text)}


def verify(db, token, answer):
    """Raise 428 when the check is missing, 400 when it is wrong, expired or reused."""
    if not token or not answer:
        raise HTTPException(428, "Complete the security check (type the characters in the image).")
    try:
        claims = jwt.decode(token, settings().jwt_secret, algorithms=["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(400, "The security check expired. Load a new image and try again.")
    used = digest("captcha:" + claims.get("n", ""))
    if claims.get("p") != "captcha" or db.scalar(select(LoginAttempt.id).where(LoginAttempt.key == used)):
        raise HTTPException(400, "The security check expired. Load a new image and try again.")
    db.add(LoginAttempt(key=used))  # one use only
    db.commit()
    if not secrets.compare_digest(claims["h"], _hash(claims["n"], answer)):
        raise HTTPException(400, "The security check characters do not match. Try the new image.")
