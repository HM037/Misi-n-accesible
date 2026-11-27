"""Sonidos de Misión Accesible (versión de escritorio).

Port del motor ZzFX v1.2.3 (Frank Force, licencia MIT,
https://github.com/KilledByAPixel/ZzFX) usado en la versión web. Los sonidos
se generan en el propio programa, así que no hay archivos de audio que
instalar. En Windows se reproducen con winsound, que viene con Python.
En otros sistemas la app sigue funcionando sin sonido.
"""

import math
import os
import random
import struct
import tempfile
import wave

try:
    import winsound  # Solo existe en Windows, donde se usa la app.
except ImportError:  # pragma: no cover
    winsound = None

RATE = 44100
PI2 = math.pi * 2

# Estado global del sonido, lo ajusta la configuración de la app.
ESTADO = {"activo": True, "volumen": 0.6}
_ultimo_archivo = None


def _signo(v):
    return 1 if v > 0 else -1


def construir(volume=1, randomness=0.05, frequency=220, attack=0, sustain=0,
              release=0.1, shape=0, shapeCurve=1, slide=0, deltaSlide=0,
              pitchJump=0, pitchJumpTime=0, repeatTime=0, noise=0,
              modulation=0, bitCrush=0, delay=0, sustainVolume=1, decay=0,
              tremolo=0):
    """Genera las muestras de un sonido ZzFX. Mismos parámetros que en JS."""
    frequency = frequency * (1 + randomness * 2 * random.random() - randomness) * PI2 / RATE
    slide = slide * 500 * PI2 / RATE / RATE
    start_slide = slide
    start_frequency = frequency

    attack = attack * RATE + 9  # ataque mínimo para evitar un chasquido
    decay *= RATE
    sustain *= RATE
    release *= RATE
    delay *= RATE
    deltaSlide *= 500 * PI2 / RATE ** 3
    modulation *= PI2 / RATE
    pitchJump *= PI2 / RATE
    pitchJumpTime *= RATE
    repeatTime = int(repeatTime * RATE)

    length = int(attack + decay + sustain + release + delay)
    bc = int(bitCrush * 100)
    b = []
    t = 0.0
    tm = 0
    i = 0
    j = 1
    r = 0
    c = 0
    s = 0.0

    while i < length:
        c += 1
        if bc == 0 or c % bc == 0:
            # Forma de onda
            if shape:
                if shape > 1:
                    if shape > 2:
                        if shape > 3:
                            wave = math.sin(math.fmod(t, PI2) ** 3)
                        else:
                            wave = max(min(math.tan(t), 1), -1)
                    else:
                        wave = 1 - math.fmod(math.fmod(2 * t / PI2, 2) + 2, 2)
                else:
                    wave = 1 - 4 * abs(math.floor(t / PI2 + 0.5) - t / PI2)
            else:
                wave = math.sin(t)

            trem = (1 - tremolo + tremolo * math.sin(PI2 * i / repeatTime)) if repeatTime else 1

            # Envolvente
            if i < attack:
                env = i / attack
            elif i < attack + decay:
                env = 1 - ((i - attack) / decay) * (1 - sustainVolume)
            elif i < attack + decay + sustain:
                env = sustainVolume
            elif i < length - delay:
                env = (length - i - delay) / release * sustainVolume
            else:
                env = 0

            s = trem * _signo(wave) * (abs(wave) ** shapeCurve) * volume * env

            if delay:
                if delay > i:
                    anterior = 0
                else:
                    factor = 1 if i < length - delay else (length - i) / delay
                    anterior = factor * b[int(i - delay)] / 2
                s = s / 2 + anterior

        slide += deltaSlide
        frequency += slide
        f = frequency * math.cos(modulation * tm)
        tm += 1
        t += f - f * noise * (1 - math.fmod((math.sin(i) + 1) * 1e9, 2))

        if j:
            j += 1
            if j > pitchJumpTime:
                frequency += pitchJump
                start_frequency += pitchJump
                j = 0

        if repeatTime:
            r += 1
            if r % repeatTime == 0:
                frequency = start_frequency
                slide = start_slide
                j = j or 1

        b.append(s)
        i += 1

    return b


def _parametros(nombre, f=None):
    """Instrumentos de la versión web. Cada uno devuelve los parámetros de construir()."""
    if nombre == "piano":
        return [0.8, 0, f, 0, 0.1, 0.1, 1, 1.5, 0, 0, 0, 0, 0, 0, 0, 0.1, 0.01]
    if nombre == "campana":
        return [0.45, 0, f or 1318, 0.005, 0, 0.7]
    if nombre == "tambor":
        return [0.6, 0, 129, 0.01, 0, 0.15, 0, 1, 0, 0, 0, 0, 0, 5]
    if nombre == "suave":
        return [0.4, 0, f, 0.01, 0.08, 0.15, 1, 1]
    if nombre == "paso":
        return [0.35, 0, 520, 0, 0.02, 0.04, 1, 1]
    if nombre == "giro":
        return [0.3, 0, 330, 0, 0.03, 0.06, 1, 1, 0, 0, 200, 0.03]
    if nombre == "choque":
        return [0.6, 0, 90, 0.01, 0.08, 0.3, 4, 1, 0, 0, 0, 0, 0, 1]
    # pitido (por defecto), con duración opcional d
    return None


def _muestras_de_nota(nota):
    """Convierte una nota de una secuencia en muestras, como INST[...] de la web."""
    nombre = nota.get("i", "pitido")
    f = nota.get("f")
    d = nota.get("d")
    params = _parametros(nombre, f)
    if params is None:  # pitido
        params = [0.5, 0, f, 0.01, max(0, (d or 0.2) - 0.06), 0.05]
    return construir(*params)


def _mezclar(elementos, duracion_total):
    """elementos: lista de (inicio_segundos, muestras, pan, ganancia). Devuelve estéreo."""
    n = int(duracion_total * RATE) + 1
    izq = [0.0] * n
    der = [0.0] * n
    for inicio, muestras, pan, ganancia in elementos:
        pos = int(inicio * RATE)
        izq_g = 1 - max(0.0, pan)
        der_g = 1 + min(0.0, pan)
        for k, v in enumerate(muestras):
            if pos + k >= n:
                break
            izq[pos + k] += v * ganancia * izq_g
            der[pos + k] += v * ganancia * der_g
    return izq, der


def _escribir_wav(izq, der):
    ruta = os.path.join(tempfile.gettempdir(), f"mision_{random.randrange(10**9)}.wav")
    datos = bytearray()
    for a, b in zip(izq, der):
        a = int(max(-1.0, min(1.0, a)) * 32767)
        b = int(max(-1.0, min(1.0, b)) * 32767)
        datos += struct.pack("<hh", a, b)
    with wave.open(ruta, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(bytes(datos))
    return ruta


def _reproducir(izq, der):
    """Reproduce en segundo plano. Sustituye al sonido anterior, como la web."""
    global _ultimo_archivo
    if not ESTADO["activo"] or winsound is None:
        return
    ruta = _escribir_wav(izq, der)
    winsound.PlaySound(ruta, winsound.SND_FILENAME | winsound.SND_ASYNC)
    if _ultimo_archivo:
        try:
            os.remove(_ultimo_archivo)
        except OSError:
            pass
    _ultimo_archivo = ruta


def secuencia(notas):
    """Reproduce una secuencia de notas, una tras otra (como tocar() en la web)."""
    if not ESTADO["activo"]:
        return 0.0
    t = 0.06
    elementos = []
    for nota in notas:
        muestras = _muestras_de_nota(nota)
        duracion = len(muestras) / RATE
        ganancia = nota.get("v", 1) * ESTADO["volumen"]
        elementos.append((t, muestras, nota.get("pan", 0), ganancia))
        t += (nota.get("d") or duracion) + (nota.get("g") or 0)
    total = t
    izq, der = _mezclar(elementos, total)
    _reproducir(izq, der)
    return total


# Efectos de retroalimentación: (instrumento, frecuencia, segundos después)
EFECTOS = {
    "ok": [("piano", 784, 0), ("piano", 1047, 0.11)],
    "err": [("suave", 196, 0), ("suave", 165, 0.13)],
    "ins": [("piano", 523, 0), ("piano", 659, 0.1), ("piano", 784, 0.2),
            ("piano", 1047, 0.3), ("campana", 2093, 0.45)],
    "pista": [("campana", 1318, 0)],
}


def efecto(nombre):
    """Efecto de acierto (ok), error (err), insignia (ins) o pista (pista)."""
    if not ESTADO["activo"]:
        return
    elementos = []
    fin = 0.0
    for instrumento, frecuencia, retraso in EFECTOS[nombre]:
        muestras = _muestras_de_nota({"i": instrumento, "f": frecuencia})
        elementos.append((0.05 + retraso, muestras, 0, ESTADO["volumen"]))
        fin = max(fin, 0.05 + retraso + len(muestras) / RATE)
    izq, der = _mezclar(elementos, fin)
    _reproducir(izq, der)


def sonido_mision(mision):
    """Sonido propio de una misión (Alt+S en la versión web)."""
    notas = mision.get("s")
    if notas:
        secuencia(notas)
        return True
    return False


def sonar_robot(instrucciones, indice_choque=None):
    """Suena cada instrucción del robot. Si hay choque, suena el golpe en esa instrucción."""
    if not ESTADO["activo"] or not instrucciones:
        return 0.0
    notas = []
    for k, instruccion in enumerate(instrucciones):
        if indice_choque is not None and k == len(instrucciones) - 1:
            tipo = "choque"
        else:
            tipo = "paso" if instruccion == "A" else "giro"
        notas.append({"i": tipo, "d": 0.17})
    return secuencia(notas)


def configurar(activo, volumen):
    ESTADO["activo"] = bool(activo)
    ESTADO["volumen"] = max(0.0, min(1.0, float(volumen)))
