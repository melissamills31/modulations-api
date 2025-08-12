from fastapi import FastAPI, Body, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Literal, Optional, List
from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED
import tempfile
import datetime

from music21 import stream, chord, note, key, meter, metadata, tempo, expressions, interval, pitch

app = FastAPI(title="Modulations API", version="1.0")

# CORS (relax now; restrict to your Base44 domain later)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

METHODS = [
    "pivot_vi_to_ii",
    "pivot_IV_to_V_of_ii",
    "chromatic_mediant",
    "direct",
    "rel_minor_then_parallel",
    "enharmonic_V7b9",
    "sequence_by_thirds",
    "common_tone",
]

LABELS = {
    "pivot_vi_to_ii": "Pivot Chord: vi in C = ii in E♭",
    "pivot_IV_to_V_of_ii": "Pivot Chord: IV in C = V/ii in E♭",
    "chromatic_mediant": "Chromatic Mediants",
    "direct": "Direct (Phrase) Modulation",
    "rel_minor_then_parallel": "Via Relative Minor → Parallel Major",
    "enharmonic_V7b9": "Enharmonic: V7♭9 reinterpreted",
    "sequence_by_thirds": "Sequential by Thirds",
    "common_tone": "Common-Tone Modulation",
}

PATHS = {
    "pivot_vi_to_ii":      ["C", "Am", "B-", "E-"],
    "pivot_IV_to_V_of_ii": ["C", "F", "B-", "E-"],
    "chromatic_mediant":   ["C", "A-", "E-"],
    "direct":              ["C", "E-"],
    "rel_minor_then_parallel": ["C", "Am", "F", "E-"],
    "enharmonic_V7b9":     ["C", "G7", "G-7", "E-"],
    "sequence_by_thirds":  ["C", "A-", "F", "D-", "E-"],
    "common_tone":         ["C", "E", "B-", "E-"],
}

class ModulationRequest(BaseModel):
    tonic_from: str = "C"     # e.g., "C"
    tonic_to: str = "E-"      # e.g., "E-" (E-flat)
    method: Literal[
        "pivot_vi_to_ii",
        "pivot_IV_to_V_of_ii",
        "chromatic_mediant",
        "direct",
        "rel_minor_then_parallel",
        "enharmonic_V7b9",
        "sequence_by_thirds",
        "common_tone",
    ] = "pivot_vi_to_ii"
    include_midi: bool = True
    title: Optional[str] = "C → E♭: Modulation Example"
    tempo_qpm: int = 72

def chord_from_symbol(sym: str):
    """Return a music21.chord.Chord for very simple symbols like C, Am, B-, G7, etc.
       Uses equal-tempered construction via intervals on a fixed octave (4)."""
    # Normalize flats notation: keep '-' as flat for music21 Pitch (e.g., 'E-4')
    # Parse root + quality
    root = ''
    quality = ''

    # Root letter (A-G)
    if not sym:
        raise ValueError("Empty chord symbol.")
    root = sym[0].upper()
    rest = sym[1:]

    accidental = ''
    if rest.startswith('-'):   # flat
        accidental = '-'
        rest = rest[1:]
    elif rest.startswith('#'): # sharp
        accidental = '#'
        rest = rest[1:]

    # Quality: 'm' for minor triad, '7' for dominant 7 (add m7). Can combine like 'm7' though we don't use it here.
    is_minor = False
    add_dom7 = False
    if rest.startswith('maj7'):
        # Not used in our examples, but handle gracefully as major triad + major 7
        rest = rest[4:]
        is_minor = False
        add_dom7 = False  # We'll treat maj7 differently below if ever needed
        maj7 = True
    else:
        maj7 = False

    if rest.startswith('m'):
        is_minor = True
        rest = rest[1:]
    if rest.startswith('7'):
        add_dom7 = True
        rest = rest[1:]

    # Build root pitch at octave 4
    p_root = pitch.Pitch(root + accidental + '4')

    # Third and fifth
    third_int = interval.Interval('m3' if is_minor else 'M3')
    fifth_int = interval.Interval('P5')

    p_third = third_int.transposePitch(p_root)
    p_fifth = fifth_int.transposePitch(p_root)

    pitches = [p_root, p_third, p_fifth]

    if maj7:
        m7 = interval.Interval('M7').transposePitch(p_root)
        pitches.append(m7)
    elif add_dom7:
        m7 = interval.Interval('m7').transposePitch(p_root)
        pitches.append(m7)

    return chord.Chord(pitches)

def build_part(tonic_from: str, tonic_to: str, method: str, tempo_qpm: int, title_text: Optional[str] = None):
    prg = PATHS[method]

    p = stream.Part()
    p.id = method

    # Measure 1: setup bar with time + key
    setup = stream.Measure(number=1)
    setup.timeSignature = meter.TimeSignature('4/4')
    setup.insert(0, tempo.MetronomeMark(number=tempo_qpm))
    setup.insert(0, key.Key(tonic_from))
    setup.append(note.Rest(quarterLength=4))
    p.append(setup)

    # Label measure
    label_meas = stream.Measure()
    label_meas.append(note.Rest(quarterLength=4))
    label = LABELS.get(method, method)
    if title_text:
        label = title_text + " — " + label
    label_expr = expressions.TextExpression(label)
    label_meas.insert(0, label_expr)
    p.append(label_meas)

    # Harmony measures
    m = stream.Measure()
    m.timeSignature = meter.TimeSignature('4/4')

    for sym in prg:
        # Chord symbol text
        cs = chord.ChordSymbol(sym)
        m.append(cs)

        # Block chord
        ch = chord_from_symbol(sym)
        ch.duration.quarterLength = 4
        m.append(ch)

        # If we just hit the destination tonic, put a clear key change in a blank bar
        if sym == tonic_to:
            p.append(m)

            ks = stream.Measure()
            ks.timeSignature = meter.TimeSignature('4/4')
            ks.insert(0, key.Key(tonic_to))
            ks.append(note.Rest(quarterLength=4))
            p.append(ks)

            m = stream.Measure()
            m.timeSignature = meter.TimeSignature('4/4')

    p.append(m)
    return p

def build_score_single(req: ModulationRequest) -> stream.Score:
    s = stream.Score()
    s.metadata = metadata.Metadata()
    s.metadata.title = req.title or "Modulation Example"
    s.metadata.composer = "Generated by Modulations API"

    p = build_part(req.tonic_from, req.tonic_to, req.method, req.tempo_qpm, req.title)
    s.append(p)
    return s

def build_score_all(tonic_from: str, tonic_to: str, tempo_qpm: int, page_title: str) -> stream.Score:
    s = stream.Score()
    s.metadata = metadata.Metadata()
    s.metadata.title = page_title
    s.metadata.composer = "Generated by Modulations API"

    for meth in METHODS:
        p = build_part(tonic_from, tonic_to, meth, tempo_qpm, title_text=None)
        s.append(p)
    return s

def write_bytes(score: stream.Score, fmt: str) -> bytes:
    # Write to a temp file then read back (robust across music21 versions)
    suffix_map = {"musicxml": ".musicxml", "midi": ".mid"}
    suffix = suffix_map.get(fmt, ".out")
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        path = tmp.name
    score.write(fmt, fp=path)
    with open(path, "rb") as f:
        data = f.read()
    return data

@app.get("/health")
def health():
    return {"ok": True, "time": datetime.datetime.utcnow().isoformat() + "Z"}

@app.get("/methods")
def methods():
    return METHODS

@app.post("/modulate")
def modulate(req: ModulationRequest = Body(...)):
    score = build_score_single(req)
    mxl = write_bytes(score, "musicxml")

    midi = None
    if req.include_midi:
        midi = write_bytes(score, "midi")

    # Package ZIP
    buf = BytesIO()
    with ZipFile(buf, "w", ZIP_DEFLATED) as z:
        z.writestr("modulation.musicxml", mxl)
        if midi:
            z.writestr("modulation.mid", midi)
    buf.seek(0)

    filename = f"modulation_{req.method}_C_to_Eb.zip"
    headers = {"Content-Disposition": f'attachment; filename="{filename}"'}
    return Response(content=buf.read(), media_type="application/zip", headers=headers)

@app.get("/modulate/all")
def modulate_all(tonic_from: str = "C", tonic_to: str = "E-", tempo_qpm: int = 72, title: str = "8 Ways to Modulate: C → E♭"):
    score = build_score_all(tonic_from, tonic_to, tempo_qpm, title)
    mxl = write_bytes(score, "musicxml")

    headers = {"Content-Disposition": 'attachment; filename="C_to_Eb_all_methods.musicxml"'}
    return Response(content=mxl, media_type="application/vnd.recordare.musicxml+xml", headers=headers)
