"""Kleine PDF's maken voor de tests van de PDF-lezer, zonder extra pakketten (tools/test_pdf.py).

maak_pdf(paginas, ...) schrijft een echte PDF met tekst (Helvetica), en desgewenst een inhoud (hoofdstukken),
links, een formulier of een wachtwoord (de 'standaardbeveiliging' van PDF: RC4 met 40 bits, revisie 2).
"""
from __future__ import annotations

import hashlib
import zlib

_OPVUL = bytes.fromhex("28BF4E5E4E758A4164004E56FFFA01082E2E00B6D0683E802F0CA9FE6453697A")


def _rc4(sleutel: bytes, data: bytes) -> bytes:
    s = list(range(256))
    j = 0
    for i in range(256):
        j = (j + s[i] + sleutel[i % len(sleutel)]) % 256
        s[i], s[j] = s[j], s[i]
    i = j = 0
    uit = bytearray()
    for b in data:
        i = (i + 1) % 256
        j = (j + s[i]) % 256
        s[i], s[j] = s[j], s[i]
        uit.append(b ^ s[(s[i] + s[j]) % 256])
    return bytes(uit)


def _tekst(s: str) -> bytes:
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").encode("latin-1")


def _pdf_string(s: str) -> str:
    return "(" + _tekst(s).decode("latin-1") + ")"


def _make_fields(fields: list[dict], objs: dict, nieuw, pag_ids: list, annots: dict) -> list[int]:
    """Write the form fields; returns the top-level field objects (for /AcroForm /Fields).

    Each field: {"kind": "text" | "check" | "choice" | "radio" | "signature", "name": ..., "rect": (x0, y0, x1, y1),
    "page": 0, "label": tooltip (/TU), "value": ...}; text: "multiline", "max_len", "comb"; check: "on" (export name),
    "checked"; choice: "options", "combo"; radio: "options" as [(export name, rect), ...]; signature: "signed" as two
    colours: it is digitally signed, and looks like a box with the first colour on the left and the second on the right.
    A list ("combo": False) can have more values: "value": ["a", "b"]. "extra": more to write in the field, as it is in the PDF ('/V null'). "flags": of the box on the page (4: it prints).
    "mk": its line, background and turn ('/BC [1 0 0] /R 90'). "da": the letters ('/Helv 11 Tf 0 g'). "inherit": the kind
    and the letters are set on the group. "ticks": radio, but as tick boxes with one name. "look": False: a tick box that
    has no drawing of its own."""
    top: list[int] = []
    groups: dict[str, int] = {}
    shared: dict[str, str] = {}

    def appearance(w: float, h: float, body: str = "") -> int:
        oid = nieuw()
        objs[oid] = (f"<< /Type /XObject /Subtype /Form /BBox [0 0 {w} {h}] /Length {len(body)} >>\nstream\n"
                     f"{body}\nendstream").encode("latin-1")
        return oid

    def widget(f: dict, rect, extra: str) -> int:
        wid = nieuw()
        page = f.get("page", 0)
        x0, y0, x1, y1 = rect
        objs[wid] = (f"<< /Type /Annot /Subtype /Widget /Rect [{x0} {y0} {x1} {y1}] /P {pag_ids[page][0]} 0 R "
                     f"/F {f.get('flags', 4)} /MK << {f.get('mk', '/BC [0 0 0] /BG [0.95 0.95 1]')} >> {extra} >>").encode("latin-1")
        annots.setdefault(page, []).append(wid)
        return wid

    for f in fields:
        kind = f["kind"]
        group, _, name = f["name"].rpartition(".")
        tu = f" /TU {_pdf_string(f['label'])}" if f.get("label") else ""
        own = f" /T {_pdf_string(name)}{tu}" + (f" {f['extra']}" if f.get("extra") else "")
        da = f"/DA ({f.get('da', '/Helv 11 Tf 0 g')})"
        fid = None
        if kind == "text":
            ff = 4096 if f.get("multiline") else 1 << 24 if f.get("comb") else 0
            ml = f" /MaxLen {f['max_len']}" if f.get("max_len") else ""
            v = f" /V {_pdf_string(f['value'])}" if f.get("value") else ""
            if f.get("inherit"):
                shared[group] = f" /FT /Tx {da}"
                fid = widget(f, f["rect"], f"{own}{ml}{v}")
            else:
                fid = widget(f, f["rect"], f"/FT /Tx{own} /Ff {ff}{ml}{v} {da}")
        elif kind == "check":
            on = f.get("on", "Yes")
            w, h = f["rect"][2] - f["rect"][0], f["rect"][3] - f["rect"][1]
            yes = appearance(w, h, f"q 0 G 2 w 2 {h / 2:.1f} m {w * 0.4:.1f} 2 l {w - 2:.1f} {h - 2:.1f} l S Q")
            off = appearance(w, h)
            state = f"/{on}" if f.get("checked") else "/Off"
            look = f" /V {state} /AS {state} /AP << /N << /{on} {yes} 0 R /Off {off} 0 R >> >>"
            fid = widget(f, f["rect"], f"/FT /Btn{own}{look if f.get('look', True) else ''}")
        elif kind == "choice":
            ff = (1 << 17) if f.get("combo", True) else 0
            opts = " ".join(_pdf_string(o) for o in f["options"])
            v = f" /V {_pdf_string(f['value'])}" if isinstance(f.get("value"), str) else ""
            if isinstance(f.get("value"), list):
                v = " /V [" + " ".join(_pdf_string(o) for o in f["value"]) + "]"
            fid = widget(f, f["rect"], f"/FT /Ch{own} /Ff {ff} /Opt [{opts}]{v} {da}")
        elif kind == "signature":
            extra = ""
            if f.get("signed"):
                w, h = f["rect"][2] - f["rect"][0], f["rect"][3] - f["rect"][1]
                left, right = (" ".join(str(c) for c in rgb) for rgb in f["signed"])
                look = appearance(w, h, f"{left} rg 0 0 {w / 2} {h} re f {right} rg {w / 2} 0 {w / 2} {h} re f")
                sid = nieuw()
                objs[sid] = (b"<< /Type /Sig /Filter /Adobe.PPKLite /SubFilter /adbe.pkcs7.detached /Name (J. Jansen) "
                             b"/ByteRange [0 100 200 100] /Contents <3082> >>")
                extra = f" /V {sid} 0 R /AP << /N {look} 0 R >>"
            fid = widget(f, f["rect"], f"/FT /Sig{own}{extra}")
        elif kind == "radio":
            fid = nieuw()
            kids = []
            for export, rect in f["options"]:
                if not f.get("look", True):
                    kids.append(widget(f, rect, f"/Parent {fid} 0 R"))
                    continue
                w, h = rect[2] - rect[0], rect[3] - rect[1]
                on = appearance(w, h, f"q 0 g {w / 2:.1f} {h / 2:.1f} m {w / 2 + 0.1:.1f} {h / 2:.1f} l "
                                      f"{h / 2:.1f} w 1 J S Q")
                off = appearance(w, h)
                state = f"/{export}" if f.get("value") == export else "/Off"
                kid = widget(f, rect, f"/Parent {fid} 0 R /AS {state} /AP << /N << /{export} {on} 0 R "
                                      f"/Off {off} 0 R >> >>")
                kids.append(kid)
            v = f" /V /{f['value']}" if f.get("value") else ""
            objs[fid] = (f"<< /FT /Btn /Ff {0 if f.get('ticks') else (1 << 15) | (1 << 14)}{own}{v} /Kids ["
                         + " ".join(f"{k} 0 R" for k in kids) + "] >>").encode("latin-1")
        if group:
            if group not in groups:
                groups[group] = nieuw()
                top.append(groups[group])
                objs[groups[group]] = b""
            gid = groups[group]
            objs[fid] = objs[fid].replace(b"<< ", f"<< /Parent {gid} 0 R ".encode(), 1)
            objs.setdefault(f"kids{gid}", []).append(fid)
        else:
            top.append(fid)
    for group, gid in groups.items():
        kids = objs.pop(f"kids{gid}")
        objs[gid] = (f"<< /T {_pdf_string(group)}{shared.get(group, '')} /Kids [" + " ".join(f"{k} 0 R" for k in kids)
                     + "] >>").encode("latin-1")
    return top


def _write_packed(pad, objs: dict[int, bytes], owner: str) -> None:
    """The same objects as PDF 1.5: all that are not a stream packed together in one stream, as Acrobat saves. owner: also
    protected against changes with only an owner password (it opens without one), the way official forms are published."""
    ident, key = b"0123456789abcdef", b""
    pack, protect, table = (max(objs) + i for i in (1, 2, 3))
    if owner:
        o_value = _rc4(hashlib.md5((owner.encode() + _OPVUL)[:32]).digest()[:5], _OPVUL)
        key = hashlib.md5(_OPVUL + o_value + (-4).to_bytes(4, "little", signed=True) + ident).digest()[:5]

    def lock(nr: int, data: bytes) -> bytes:
        return _rc4(hashlib.md5(key + nr.to_bytes(3, "little") + b"\0\0").digest()[:10], data) if key else data

    out, where = bytearray(b"%PDF-1.5\n%\xe2\xe3\xcf\xd3\n"), {}
    small = [nr for nr in sorted(objs) if b"stream\n" not in objs[nr]]
    for nr in sorted(set(objs) - set(small)):
        head, data = objs[nr].split(b"stream\n", 1)
        where[nr] = (1, len(out), 0)
        out += b"%d 0 obj\n" % nr + head + b"stream\n" + lock(nr, data.removesuffix(b"\nendstream")) + b"\nendstream\nendobj\n"
    places, bodies = b"", b""
    for i, nr in enumerate(small):
        places += b"%d %d " % (nr, len(bodies))
        bodies += objs[nr] + b" "
        where[nr] = (2, pack, i)
    data = lock(pack, zlib.compress(places + bodies))
    where[pack] = (1, len(out), 0)
    out += (b"%d 0 obj\n<< /Type /ObjStm /N %d /First %d /Filter /FlateDecode /Length %d >>\nstream\n"
            % (pack, len(small), len(places), len(data))) + data + b"\nendstream\nendobj\n"
    if owner:
        where[protect] = (1, len(out), 0)
        out += (b"%d 0 obj\n<< /Filter /Standard /V 1 /R 2 /P -4 /O <%s> /U <%s> >>\nendobj\n"
                % (protect, o_value.hex().encode(), _rc4(key, _OPVUL).hex().encode()))
    where[table] = (1, len(out), 0)
    rows = b"".join(kind.to_bytes(1, "big") + a.to_bytes(4, "big") + b.to_bytes(2, "big")
                    for kind, a, b in (where.get(nr, (0, 0, 65535)) for nr in range(table + 1)))
    ids = b"<%s> <%s>" % (ident.hex().encode(), ident.hex().encode())
    out += (b"%d 0 obj\n<< /Type /XRef /Size %d /W [1 4 2] /Root 1 0 R /ID [%s] %s /Length %d >>\nstream\n"
            % (table, table + 1, ids, b"/Encrypt %d 0 R" % protect if owner else b"", len(rows))) + rows
    out += b"\nendstream\nendobj\nstartxref\n%d\n%%%%EOF\n" % where[table][1]
    with open(pad, "wb") as f:
        f.write(bytes(out))


def maak_pdf(pad, paginas: list[list[str]], titel: str = "", hoofdstukken: list[tuple[str, int]] | None = None,
             link_naar: int | None = None, web_link: str = "", formulier: bool = False, wachtwoord: str = "",
             ingepakt: bool = False, liggend: bool = False, fields: list[dict] | None = None,
             rotate: int = 0, notes: list[dict] | None = None, packed: bool = False, owner: str = "",
             xfa: bool = False, need_looks: bool = False, rights: bool = False, same: str = "", crop: tuple | None = None,
             size: tuple[int, int] | None = None) -> None:
    """paginas: per pagina de regels tekst. hoofdstukken: (titel, pagina vanaf 0). link_naar: een link op pagina 1
    naar die pagina ('Ga naar ...'). web_link: een link naar een website op pagina 1. ingepakt: de inhoud van de
    pagina's met Flate ingepakt.

    fields: a real form to fill in (see _make_fields): text (one line or more), check boxes, a choice list, radio
    buttons and a signature field, with a dotted name ('address.street') for a field inside a group.
    rotate: /Rotate on every page (0, 90, 180 or 270).
    notes: what somebody put on a page with another program, each {"kind": "Stamp" | "Ink" | "Highlight" | "Text",
    "page": 0, "rect": (x0, y0, x1, y1), "rgb": (r, g, b) from 0 to 1, "text": what it says}. It looks like a box in that
    colour.
    packed, owner: see _write_packed. xfa: the form is there a second time, as XML (as Adobe LiveCycle makes them).
    need_looks: the program that shows the form has to draw all boxes itself (/NeedAppearances). rights: Adobe Reader may
    save this form ('usage rights': a signature over the file as it is). same: every page is the first one again, as one
    "stream", or as one "list" of streams. crop: the /CropBox (x0, y0, x1, y1) of every page. size: the width and height of
    every page in points, when it is not A4."""
    b, h = size or ((842, 595) if liggend else (595, 842))
    objs: dict[int, bytes] = {}
    n_pag = len(paginas)
    # 1 catalogus, 2 paginaboom, 3 lettertype, 4 info; dan per pagina: pagina + inhoud; dan de rest.
    volgende = 5
    pag_ids = []
    for _ in range(n_pag):
        pag_ids.append((volgende, volgende + 1))
        volgende += 2
    extra = volgende

    def nieuw() -> int:
        nonlocal extra
        extra += 1
        return extra - 1

    annots: dict[int, list[int]] = {}
    if link_naar is not None:
        lid = nieuw()
        objs[lid] = (f"<< /Type /Annot /Subtype /Link /Rect [72 600 300 620] /Border [0 0 0] "
                     f"/Dest [{pag_ids[link_naar][0]} 0 R /XYZ 0 842 0] >>").encode()
        annots.setdefault(0, []).append(lid)
    if web_link:
        lid = nieuw()
        objs[lid] = (f"<< /Type /Annot /Subtype /Link /Rect [72 560 300 580] /Border [0 0 0] "
                     f"/A << /S /URI /URI ({web_link}) >> >>").encode()
        annots.setdefault(0, []).append(lid)
    veld_id = None
    if formulier:
        veld_id = nieuw()
        objs[veld_id] = (f"<< /Type /Annot /Subtype /Widget /FT /Tx /T (naam) /Rect [72 500 300 520] "
                         f"/P {pag_ids[0][0]} 0 R /F 4 >>").encode()
        annots.setdefault(0, []).append(veld_id)
    for note in notes or []:
        (x0, y0, x1, y1), rgb = note["rect"], " ".join(str(c) for c in note["rgb"])
        look, nid = nieuw(), nieuw()
        draw = f"{rgb} rg 0 0 {x1 - x0} {y1 - y0} re f"
        objs[look] = (f"<< /Type /XObject /Subtype /Form /BBox [0 0 {x1 - x0} {y1 - y0}] /Length {len(draw)} >>\nstream\n"
                      f"{draw}\nendstream").encode()
        says = f" /Contents {_pdf_string(note['text'])}" if note.get("text") else ""
        objs[nid] = (f"<< /Type /Annot /Subtype /{note['kind']} /Rect [{x0} {y0} {x1} {y1}] /F 4{says} "
                     f"/AP << /N {look} 0 R >> >>").encode("latin-1")
        annots.setdefault(note.get("page", 0), []).append(nid)
    field_ids: list[int] = []
    if fields:
        field_ids = _make_fields(fields, objs, nieuw, pag_ids, annots)
    for i, regels in enumerate(paginas):
        pid, cid = pag_ids[i]
        inhoud = b"BT /F1 14 Tf 72 " + str(h - 72).encode() + b" Td 18 TL\n"
        for r in regels:
            inhoud += b"(" + _tekst(r) + b") Tj T*\n"
        inhoud += b"ET"
        objs[cid] = inhoud   # stroom; wordt hieronder ingepakt
        a = annots.get(i)
        annot = (" /Annots [" + " ".join(f"{x} 0 R" for x in a) + "]") if a else ""
        draai = f" /Rotate {rotate}" if rotate else ""
        if crop:
            draai += " /CropBox [" + " ".join(str(c) for c in crop) + "]"
        if same:
            cid = pag_ids[0][1]
            if same == "list":
                if i == 0:
                    whole = nieuw()
                    objs[whole] = f"[{cid} 0 R]".encode()
                cid = whole
        objs[pid] = (f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {b} {h}] /Contents {cid} 0 R "
                     f"/Resources << /Font << /F1 3 0 R >> >>{annot}{draai} >>").encode()
    outline = ""
    if hoofdstukken:
        oid = nieuw()
        ids = [nieuw() for _ in hoofdstukken]
        for j, (naam, pag) in enumerate(hoofdstukken):
            delen = [f"/Title ({naam})", f"/Parent {oid} 0 R", f"/Dest [{pag_ids[pag][0]} 0 R /XYZ 0 {h} 0]"]
            if j:
                delen.append(f"/Prev {ids[j - 1]} 0 R")
            if j < len(ids) - 1:
                delen.append(f"/Next {ids[j + 1]} 0 R")
            objs[ids[j]] = ("<< " + " ".join(delen) + " >>").encode()
        objs[oid] = f"<< /Type /Outlines /First {ids[0]} 0 R /Last {ids[-1]} 0 R /Count {len(ids)} >>".encode()
        outline = f" /Outlines {oid} 0 R /PageMode /UseOutlines"
    acro = f" /AcroForm << /Fields [{veld_id} 0 R] >>" if veld_id else ""
    if field_ids:
        acro = (" /AcroForm << /Fields [" + " ".join(f"{x} 0 R" for x in field_ids) + "] "
                "/DA (/Helv 0 Tf 0 g) /DR << /Font << /Helv 3 0 R >> >>" + (" /XFA (<xdp/>)" if xfa else "")
                + (" /NeedAppearances true" if need_looks else "") + " >>")
    elif xfa:
        acro = " /AcroForm << /Fields [] /XFA (<xdp/>) >>"
    if rights:
        acro += " /Perms << /UR3 << /Type /Sig /Filter /Adobe.PPKLite /ByteRange [0 100 200 100] /Contents <3082> >> >>"
    objs[1] = f"<< /Type /Catalog /Pages 2 0 R{outline}{acro} >>".encode()
    objs[2] = ("<< /Type /Pages /Kids [" + " ".join(f"{p} 0 R" for p, _c in pag_ids) +
               f"] /Count {n_pag} >>").encode()
    objs[3] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"
    objs[4] = b"<< /Title (" + _tekst(titel) + b") /Author (BugOS test) /Producer (pdf_maker) >>"
    stromen = {cid for _p, cid in pag_ids}
    if packed or owner:
        for cid in stromen:
            objs[cid] = b"<< /Length %d >>\nstream\n" % len(objs[cid]) + objs[cid] + b"\nendstream"
        _write_packed(pad, objs, owner)
        return

    # Beveiliging (revisie 2): de sleutel komt uit het wachtwoord, de O-waarde en de rechten.
    sleutel = b""
    encrypt = ""
    bestand_id = hashlib.md5(b"bugos-test" + titel.encode()).digest()
    if wachtwoord:
        eigenaar = (wachtwoord.encode() + _OPVUL)[:32]
        o_sleutel = hashlib.md5(eigenaar).digest()[:5]
        o_waarde = _rc4(o_sleutel, (wachtwoord.encode() + _OPVUL)[:32])
        rechten = -4   # alles mag
        sleutel = hashlib.md5((wachtwoord.encode() + _OPVUL)[:32] + o_waarde + rechten.to_bytes(4, "little", signed=True)
                              + bestand_id).digest()[:5]
        u_waarde = _rc4(sleutel, _OPVUL)
        eid = nieuw()
        objs[eid] = (b"<< /Filter /Standard /V 1 /R 2 /O <" + o_waarde.hex().encode() + b"> /U <"
                     + u_waarde.hex().encode() + b"> /P -4 >>")
        encrypt = f" /Encrypt {eid} 0 R"

    def versleuteld(nr: int, data: bytes) -> bytes:
        if not sleutel:
            return data
        k = hashlib.md5(sleutel + nr.to_bytes(3, "little") + (0).to_bytes(2, "little")).digest()[:10]
        return _rc4(k, data)

    if wachtwoord:
        # Strings in de info versleutelen (de titel), anders klopt het niet.
        objs[4] = (b"<< /Title <" + versleuteld(4, titel.encode("latin-1")).hex().encode() + b"> /Producer <"
                   + versleuteld(4, b"pdf_maker").hex().encode() + b"> >>")

    uit = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    plekken = {}
    for nr in sorted(objs):
        plekken[nr] = len(uit)
        if nr in stromen:
            data = objs[nr]
            filter_ = ""
            if ingepakt:
                data = zlib.compress(data)
                filter_ = " /Filter /FlateDecode"
            data = versleuteld(nr, data)
            uit += f"{nr} 0 obj\n<< /Length {len(data)}{filter_} >>\nstream\n".encode() + data + b"\nendstream\nendobj\n"
        else:
            uit += f"{nr} 0 obj\n".encode() + objs[nr] + b"\nendobj\n"
    xref = len(uit)
    hoogste = max(objs)
    uit += f"xref\n0 {hoogste + 1}\n0000000000 65535 f \n".encode()
    for nr in range(1, hoogste + 1):
        if nr in plekken:
            uit += f"{plekken[nr]:010d} 00000 n \n".encode()
        else:
            uit += b"0000000000 65535 f \n"
    uit += (f"trailer\n<< /Size {hoogste + 1} /Root 1 0 R /Info 4 0 R{encrypt} /ID [<{bestand_id.hex()}> "
            f"<{bestand_id.hex()}>] >>\nstartxref\n{xref}\n%%EOF\n").encode()
    with open(pad, "wb") as f:
        f.write(bytes(uit))
