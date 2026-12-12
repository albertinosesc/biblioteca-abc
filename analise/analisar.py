#!/usr/bin/env python3
"""Analisador ABC pela regra de melodia (catalogo-piano/regras/melodia.md v2).

Extrai a voz melódica principal (primeira voz), ignora cifras, outras
vozes e letra, e calcula E/N/F (0-4 cada, soma 0-12).
Acidentes fora da tonalidade contam POR TIPO (decisão de calibração);
acidentes da armadura não pontuam; bequadro que cancela a armadura conta.

Gera em dados/: dificuldade.json, catalogo-ordenado.json, auditoria.json,
auditoria.md, modalidades.json, piloto-100.json.
Não altera musicas/, index.html nem a planilha.
"""
import hashlib
import json
import re
import unicodedata
from collections import Counter, defaultdict
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MUSICAS = ROOT / "musicas"
DADOS = ROOT / "dados"

LETTER_PC = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
LETTERS = "CDEFGAB"
MODE_SCALE = {
    "ionian": [0, 2, 4, 5, 7, 9, 11], "major": [0, 2, 4, 5, 7, 9, 11],
    "dorian": [0, 2, 3, 5, 7, 9, 10], "phrygian": [0, 1, 3, 5, 7, 8, 10],
    "lydian": [0, 2, 4, 6, 7, 9, 11], "mixolydian": [0, 2, 4, 5, 7, 9, 10],
    "aeolian": [0, 2, 3, 5, 7, 8, 10], "minor": [0, 2, 3, 5, 7, 8, 10],
    "locrian": [0, 1, 3, 5, 6, 8, 10],
}
MODE_ALIASES = [
    (r"mixolydian|mix", "mixolydian"), (r"dorian|dor", "dorian"),
    (r"phrygian|phr", "phrygian"), (r"lydian|lyd", "lydian"),
    (r"locrian|loc", "locrian"), (r"aeolian|ael", "aeolian"),
    (r"minor|min|m", "minor"), (r"major|maj", "major"),
    (r"ionian|ion", "ionian"),
]
CHORD_RE = re.compile(
    r"^\(?[A-G][#b]?(?:maj|min|m|dim|aug|sus|add|ø|°|\+)?\d*"
    r"(?:[#b]\d+)?(?:\(\d+\))?(?:/[A-Ga-g][#b]?\+?)?\)?$")


def parse_key(kstr):
    """Retorna (armadura {letra: alteração}, conjunto de classes da escala)."""
    if not kstr:
        return {}, set(range(12))
    s = kstr.strip()
    low = s.lower()
    if low.startswith("none"):
        return {}, set(range(12))
    if low.startswith("hp"):  # gaita escocesa: Fá# e Dó#
        sig = {"F": 1, "C": 1}
        return sig, {(LETTER_PC[l] + sig.get(l, 0)) % 12 for l in LETTERS}
    m = re.match(r"^([A-Ga-g])([#b♯♭]?)\s*(.*)$", s)
    if not m:
        return {}, set(range(12))
    tonic_letter = m.group(1).upper()
    tonic_alter = {"#": 1, "♯": 1, "b": -1, "♭": -1}.get(m.group(2), 0)
    rest = m.group(3).strip()
    mode = "major"
    rest_low = rest.lower()
    for pat, name in MODE_ALIASES:
        if re.match(rf"(?:{pat})\b", rest_low) or rest_low == pat:
            mode = name
            rest = rest[re.match(rf"(?:{pat})", rest_low).end():]
            break
    tonic_pc = (LETTER_PC[tonic_letter] + tonic_alter) % 12
    scale = MODE_SCALE[mode]
    sig = {}
    start = LETTERS.index(tonic_letter)
    for i, step in enumerate(scale):
        letter = LETTERS[(start + i) % 7]
        diff = (tonic_pc + step - LETTER_PC[letter]) % 12
        if diff > 6:
            diff -= 12
        if diff:
            sig[letter] = diff
    # acidentes explícitos na armadura, ex.: K:D ^f =c
    for acc, letter in re.findall(r"(\^\^|__|[\^_=])([A-Ga-g])", rest):
        sig[letter.upper()] = {"^": 1, "^^": 2, "_": -1, "__": -2, "=": 0}[acc]
        if sig[letter.upper()] == 0:
            del sig[letter.upper()]
    pcs = {(LETTER_PC[l] + sig.get(l, 0)) % 12 for l in LETTERS}
    return sig, pcs


def split_header_body(text):
    """Separa cabeçalho (campos) do corpo; devolve (campos, linhas do corpo)."""
    fields = []
    body = []
    in_body = False
    for raw in text.splitlines():
        line = raw.rstrip("\r")
        if not in_body:
            m = re.match(r"^([A-Za-z]):\s?(.*)$", line)
            if m and m.group(1) != "w":
                fields.append((m.group(1), m.group(2).strip()))
                if m.group(1) == "K":
                    in_body = True
                continue
            if line.strip() == "" or line.startswith("%"):
                continue
            in_body = True
        body.append(line)
    return fields, body


class Analyzer:
    def __init__(self, text):
        self.text = text
        self.fields, self.body_lines = split_header_body(text)
        fdict = defaultdict(list)
        for k, v in self.fields:
            fdict[k].append(v)
        self.fdict = fdict
        self.key_sig, self.scale_pcs = parse_key(
            fdict["K"][-1] if fdict.get("K") else "")
        self.unit = self._parse_unit(fdict["L"][-1] if fdict.get("L") else "")
        self.meter = fdict["M"][-1] if fdict.get("M") else ""
        # vozes declaradas no cabeçalho
        self.declared_voices = []
        for v in fdict.get("V", []):
            vid = v.split()[0] if v.split() else v
            if vid not in self.declared_voices:
                self.declared_voices.append(vid)
        self.current_voice = self.declared_voices[0] if self.declared_voices else None
        self.principal_voice = self.current_voice
        self.voices_seen = list(self.declared_voices)
        # resultados
        self.pitches = []          # alturas MIDI da melodia (com enfeites)
        self.durations = []        # durações (Fraction da semibreve), sem enfeites
        self.accidental_types = set()
        self.has_chords = False
        self.has_grace = False
        self.has_tie = False
        self.has_rest = False
        self.min_rest = None
        self.tuplets = set()
        self.meter_changes = 0
        self.broken_rhythm = False
        self.dotted = False
        self.bar_accidentals = {}  # (letra, oitava) -> alteração no compasso
        self.tuplet_left = 0
        self.tuplet_factor = Fraction(1)

    @staticmethod
    def _parse_unit(s):
        m = re.match(r"^(\d+)\s*/\s*(\d+)$", (s or "").strip())
        if m:
            return Fraction(int(m.group(1)), int(m.group(2)))
        return Fraction(1, 8)

    # ---------- varredura do corpo ----------
    def run(self):
        for line in self.body_lines:
            if line.startswith("%%"):
                continue
            if re.match(r"^[wW]:", line):
                continue
            m = re.match(r"^V:\s*(\S+)", line)
            if m:
                self._set_voice(m.group(1))
                continue
            m = re.match(r"^([KML]):\s*(.*)$", line)
            if m:  # campo no meio do corpo
                self._inline_field(m.group(1), m.group(2).strip())
                continue
            if re.match(r"^[A-Za-z]:", line):
                continue
            self._scan(line)
        return self

    def _set_voice(self, vid):
        if vid not in self.voices_seen:
            self.voices_seen.append(vid)
        if self.principal_voice is None:
            self.principal_voice = vid
        self.current_voice = vid

    def _is_principal(self):
        return self.principal_voice is None or self.current_voice == self.principal_voice

    def _inline_field(self, kind, value):
        if kind == "V":
            self._set_voice(value.split()[0] if value.split() else value)
        elif kind == "K":
            self.key_sig, self.scale_pcs = parse_key(value)
            self.bar_accidentals.clear()
        elif kind == "M":
            if self._is_principal():
                self.meter_changes += 1
            self.meter = value
        elif kind == "L":
            self.unit = self._parse_unit(value)

    def _scan(self, line):
        i, n = 0, len(line)
        grace = False
        while i < n:
            c = line[i]
            if c == "%":
                break
            if c == '"':
                j = line.find('"', i + 1)
                if j == -1:
                    break
                if CHORD_RE.match(line[i + 1:j].strip()):
                    self.has_chords = True
                i = j + 1
                continue
            if c == "!":
                j = line.find("!", i + 1)
                i = n if j == -1 else j + 1
                continue
            if c == "{":
                grace = True
                if self._is_principal():
                    self.has_grace = True
                i += 1
                continue
            if c == "}":
                grace = False
                i += 1
                continue
            if c == "[":
                m = re.match(r"\[([A-Za-z]):([^\]]*)\]", line[i:])
                if m:
                    self._inline_field(m.group(1), m.group(2).strip())
                    i += m.end()
                    continue
                if re.match(r"\[\d", line[i:]):  # casa de repetição [1 [2
                    i += 2
                    continue
                j = line.find("]", i)
                if j == -1:
                    break
                notes = self._parse_chord(line[i + 1:j])
                i = j + 1
                dur, i = self._duration(line, i)
                if notes and self._is_principal():
                    self.pitches.append(max(notes))
                    if not grace:
                        self._add_duration(dur)
                continue
            if c == "(":
                m = re.match(r"\((\d+)(?::(\d*))?(?::(\d*))?", line[i:])
                if m and self._is_principal():
                    p = int(m.group(1))
                    q = int(m.group(2)) if m.group(2) else {2: 3, 3: 2, 4: 3, 5: 4, 6: 4, 7: 6, 8: 6, 9: 8}.get(p, p - 1)
                    r = int(m.group(3)) if m.group(3) else p
                    self.tuplets.add(p)
                    self.tuplet_left = r
                    self.tuplet_factor = Fraction(q, p)
                    i += m.end()
                    continue
                i += 1
                continue
            if c in "|:":
                self.bar_accidentals.clear()
                i += 1
                continue
            if c in "><":
                if self._is_principal():
                    self.broken_rhythm = True
                    # a nota seguinte encurta (>) ou a anterior encurtou (<):
                    # registra a figura curta resultante
                    if self.durations:
                        self.durations.append(self.durations[-1] / 2)
                i += 1
                continue
            if c == "-":
                if self._is_principal():
                    self.has_tie = True
                i += 1
                continue
            # nota ou pausa, com acidente opcional
            m = re.match(r"(\^\^|__|[\^_=])?([A-Ga-gzxXZy])", line[i:])
            if m:
                acc, letter = m.group(1), m.group(2)
                i += m.end()
                octave_marks = ""
                while i < n and line[i] in "',":
                    octave_marks += line[i]
                    i += 1
                dur, i = self._duration(line, i)
                if not self._is_principal():
                    continue
                if letter in "zxXZy":
                    if not grace:
                        self.has_rest = True
                        d = self.unit * dur
                        if letter in "ZX":
                            d = Fraction(1) * (dur if dur != 1 else 1)
                        self.min_rest = d if self.min_rest is None else min(self.min_rest, d)
                        self._add_duration(dur, is_rest=True)
                    continue
                pitch = self._pitch(acc, letter, octave_marks)
                self.pitches.append(pitch)
                if not grace:
                    self._add_duration(dur)
                continue
            i += 1

    def _parse_chord(self, inside):
        pitches = []
        for acc, letter, marks in re.findall(r"(\^\^|__|[\^_=])?([A-Ga-g])([',]*)", inside):
            if self._is_principal():
                pitches.append(self._pitch(acc or None, letter, marks))
        return pitches

    def _pitch(self, acc, letter, marks):
        upper = letter.upper()
        octave = 4 if letter.isupper() else 5
        octave += marks.count("'") - marks.count(",")
        if acc:
            alter = {"^": 1, "^^": 2, "_": -1, "__": -2, "=": 0}[acc]
            self.bar_accidentals[(upper, octave)] = alter
        elif (upper, octave) in self.bar_accidentals:
            alter = self.bar_accidentals[(upper, octave)]
        else:
            alter = self.key_sig.get(upper, 0)
        if alter != self.key_sig.get(upper, 0):
            self.accidental_types.add((upper, alter))
        return 12 * (octave + 1) + LETTER_PC[upper] + alter

    def _duration(self, line, i):
        m = re.match(r"(\d*)\s*(/*)\s*(\d*)", line[i:])
        if not m or (not m.group(1) and not m.group(2)):
            return Fraction(1), i
        num = int(m.group(1)) if m.group(1) else 1
        slashes = len(m.group(2))
        if slashes and m.group(3):
            den = int(m.group(3))
        elif slashes:
            den = 2 ** slashes
        else:
            den = 1
        return Fraction(num, den), i + m.end()

    def _add_duration(self, mult, is_rest=False):
        d = self.unit * mult
        if self.tuplet_left > 0:
            d *= self.tuplet_factor
            self.tuplet_left -= 1
        self.durations.append(d)
        # figura pontuada: duração = 3 x uma figura binária (ex.: 3/8, 3/16)
        if d.numerator == 3 and d.denominator in (4, 8, 16, 32):
            self.dotted = True

    # ---------- pontuação ----------
    def scores(self):
        pitches = self.pitches
        if pitches:
            ambito = max(pitches) - min(pitches)
            salto = max((abs(b - a) for a, b in zip(pitches, pitches[1:])), default=0)
            distintas = len(set(pitches))
        else:
            ambito = salto = distintas = 0
        e = max(
            0 if ambito <= 7 else 1 if ambito <= 12 else 2 if ambito <= 18
            else 3 if ambito <= 24 else 4,
            0 if salto <= 4 else 1 if salto <= 7 else 2 if salto <= 12
            else 3 if salto <= 14 else 4)
        n_dist = (0 if distintas <= 5 else 1 if distintas <= 8 else
                  2 if distintas <= 12 else 3 if distintas <= 17 else 4)
        tipos = len(self.accidental_types)
        n_acc = 0 if tipos == 0 else 2 if tipos <= 2 else 3 if tipos <= 6 else 4
        n = max(n_dist, n_acc)
        f = self._figure_score()
        menor = min(self.durations) if self.durations else None
        return {
            "E": e, "N": n, "F": f, "total": e + n + f,
            "perfil": f"E{e}·N{n}·F{f}",
            "ambito": ambito, "maior_salto": salto,
            "notas": distintas, "acidentes_tipos": tipos,
            "menor_figura": (f"{menor.numerator}/{menor.denominator}"
                             if menor else None),
            "ataques": len(self.durations),
        }

    def _figure_score(self):
        if not self.durations:
            return 0
        menor = min(self.durations)
        f = 0
        if menor <= Fraction(1, 32):
            f = 4
        elif menor <= Fraction(1, 16):
            f = 3
        elif menor <= Fraction(1, 8):
            f = 1
        if self.has_rest:
            if self.min_rest is not None and self.min_rest <= Fraction(1, 16):
                f = max(f, 3)
            elif self.min_rest is not None and self.min_rest <= Fraction(1, 8):
                f = max(f, 2)
            else:
                f = max(f, 1)
        if self.dotted or self.has_tie:
            f = max(f, 2)
        if self.has_grace:
            f = max(f, 3)
        if 3 in self.tuplets:
            f = max(f, 3)
        if self.tuplets - {3}:
            f = max(f, 4)
        if self.meter_changes:
            f = 4
        if self.broken_rhythm:
            # ritmo pontuado curto (colcheia/semicolcheia) = 4; longo = 2
            f = max(f, 4 if menor <= Fraction(1, 16) else 2)
        return f


def normalize_title(titulo):
    t = re.sub(r"^\s*\d+\s*[-–—]\s*", "", titulo or "")
    t = unicodedata.normalize("NFKD", t)
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()
    return t


def main():
    indice = json.loads((DADOS / "indice.json").read_text(encoding="utf-8"))
    titulos = {m["linha"]: m["titulo"] for m in indice["musicas"]}
    linhas = sorted(titulos)

    dificuldade = []
    modalidades = []
    audit_lists = defaultdict(list)
    title_groups = defaultdict(list)
    hash_groups = defaultdict(list)

    for linha in linhas:
        path = MUSICAS / f"{linha}.abc"
        raw = path.read_bytes()
        text = raw.decode("utf-8", errors="replace")
        an = Analyzer(text).run()
        sc = an.scores()
        dificuldade.append({
            "linha": linha, "total": sc["total"], "perfil": sc["perfil"],
            "ambito": sc["ambito"], "notas": sc["notas"],
            "acidentes_tipos": sc["acidentes_tipos"],
            "menor_figura": sc["menor_figura"],
            "_pico": max(sc["E"], sc["N"], sc["F"]),
        })

        # auditoria
        f = an.fdict
        xs = re.findall(r"(?m)^X:\s*(\S+)", text)
        if not xs:
            audit_lists["sem_x"].append(linha)
        else:
            try:
                if int(re.match(r"\d+", xs[0]).group()) != linha:
                    audit_lists["x_diferente_da_linha"].append(linha)
            except (ValueError, AttributeError):
                audit_lists["x_diferente_da_linha"].append(linha)
        if len(xs) > 1:
            audit_lists["mais_de_um_x"].append(linha)
        if not f.get("K"):
            audit_lists["sem_k"].append(linha)
        if not f.get("M"):
            audit_lists["sem_m"].append(linha)
        if not f.get("L"):
            audit_lists["sem_l"].append(linha)
        if not f.get("T"):
            audit_lists["sem_t"].append(linha)
        if len(raw) < 120 or sc["ataques"] < 10:
            audit_lists["muito_curtos"].append(linha)
        if an.has_chords:
            audit_lists["com_cifras"].append(linha)
        multi = len(an.voices_seen) > 1
        if multi:
            audit_lists["multiplas_vozes"].append(linha)
        if re.search(r"(?m)^w:", text):
            audit_lists["com_letra"].append(linha)
        title_groups[normalize_title(titulos[linha])].append(linha)
        hash_groups[hashlib.sha256(raw).hexdigest()].append(linha)

        # modalidade inferida (só sinais do ABC)
        sinais = []
        if multi:
            sinais.append(f"{len(an.voices_seen)} vozes")
        if an.has_chords:
            sinais.append("cifras")
        if multi:
            modalidade, confianca = "Várias vozes", "alta"
        elif an.has_chords:
            modalidade, confianca = "Melodia e cifras", "alta"
        else:
            modalidade, confianca = "Melodia", "média"
            sinais.append("uma voz, sem cifras")
        modalidades.append({
            "linha": linha, "modalidade_inferida": modalidade,
            "confianca": confianca, "sinais": sinais,
        })

    # dificuldade.json (ordenado por linha, sem campos internos)
    dif_out = [{k: v for k, v in d.items() if not k.startswith("_")}
               for d in dificuldade]
    (DADOS / "dificuldade.json").write_text(json.dumps(
        {"total": len(dif_out), "regra": "melodia v2, acidentes por tipo",
         "musicas": dif_out}, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8")

    # catalogo-ordenado.json (soma, pico, âmbito, notas distintas)
    ordenado = sorted(dificuldade,
                        key=lambda d: (d["total"], d["_pico"], d["ambito"],
                                       d["notas"], d["linha"]))
    (DADOS / "catalogo-ordenado.json").write_text(json.dumps(
        {"total": len(ordenado),
         "ordenacao": "total, pico, âmbito, notas distintas, linha",
         "musicas": [{"linha": d["linha"], "titulo": titulos[d["linha"]],
                      "total": d["total"], "perfil": d["perfil"]}
                     for d in ordenado]},
        ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    # auditoria
    dup_titles = [{"titulo_normalizado": t, "linhas": ls}
                  for t, ls in sorted(title_groups.items())
                  if t and len(ls) > 1]
    dup_abc = [{"linhas": ls} for ls in hash_groups.values() if len(ls) > 1]
    dup_abc.sort(key=lambda g: g["linhas"][0])
    contagens = {k: len(v) for k, v in sorted(audit_lists.items())}
    contagens["titulos_duplicados_grupos"] = len(dup_titles)
    contagens["titulos_duplicados_musicas"] = sum(len(g["linhas"]) for g in dup_titles)
    contagens["abc_identico_grupos"] = len(dup_abc)
    contagens["abc_identico_musicas"] = sum(len(g["linhas"]) for g in dup_abc)
    auditoria = {
        "total": len(linhas), "contagens": contagens,
        "listas": {k: audit_lists.get(k, []) for k in [
            "sem_x", "x_diferente_da_linha", "sem_k", "sem_m", "sem_l",
            "sem_t", "mais_de_um_x", "muito_curtos", "com_cifras",
            "multiplas_vozes", "com_letra"]},
        "titulos_duplicados": dup_titles,
        "abc_identico_duplicado": dup_abc,
    }
    (DADOS / "auditoria.json").write_text(
        json.dumps(auditoria, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8")

    rotulos = {
        "sem_x": "Sem campo X:", "x_diferente_da_linha": "X: diferente da linha",
        "sem_k": "Sem K: (tonalidade)", "sem_m": "Sem M: (compasso)",
        "sem_l": "Sem L: (unidade)", "sem_t": "Sem T: (título)",
        "mais_de_um_x": "Mais de um X: no arquivo",
        "muito_curtos": "Muito curtos (<120 bytes ou <10 ataques)",
        "com_cifras": "Com cifras", "multiplas_vozes": "Com múltiplas vozes",
        "com_letra": "Com letra (w:)",
        "titulos_duplicados_grupos": "Grupos de títulos duplicados (normalizados)",
        "titulos_duplicados_musicas": "Músicas em títulos duplicados",
        "abc_identico_grupos": "Grupos de ABC idêntico (hash)",
        "abc_identico_musicas": "Músicas em ABC idêntico duplicado",
    }
    md = ["# Auditoria do acervo ABC", "",
          f"Total analisado: **{len(linhas)}** arquivos em `musicas/`.",
          "Nada foi apagado ou alterado; listas completas de linhas em "
          "`dados/auditoria.json`.", "",
          "| Verificação | Quantidade |", "|---|---:|"]
    for k, rotulo in rotulos.items():
        md.append(f"| {rotulo} | {contagens.get(k, 0)} |")
    md += ["", "## Exemplos (primeiras linhas de cada lista)", ""]
    for k, rotulo in rotulos.items():
        lista = auditoria["listas"].get(k)
        if lista:
            md.append(f"- **{rotulo}**: {', '.join(map(str, lista[:20]))}"
                      + (" …" if len(lista) > 20 else ""))
    if dup_titles:
        md += ["", "## Maiores grupos de títulos duplicados", ""]
        for g in sorted(dup_titles, key=lambda g: -len(g["linhas"]))[:15]:
            md.append(f"- “{g['titulo_normalizado']}” — {len(g['linhas'])} "
                      f"músicas: {', '.join(map(str, g['linhas'][:20]))}")
    if dup_abc:
        md += ["", "## ABC idêntico duplicado (primeiros grupos)", ""]
        for g in dup_abc[:15]:
            md.append(f"- linhas {', '.join(map(str, g['linhas']))}")
    (DADOS / "auditoria.md").write_text("\n".join(md) + "\n", encoding="utf-8")

    # modalidades.json
    resumo = Counter(m["modalidade_inferida"] for m in modalidades)
    (DADOS / "modalidades.json").write_text(json.dumps(
        {"total": len(modalidades), "resumo": dict(resumo),
         "musicas": modalidades}, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8")

    # piloto-100 estratificado por total
    por_total = defaultdict(list)
    for d in dificuldade:
        if d["notas"] > 0:  # arquivos vazios (só cabeçalho) fora do piloto
            por_total[d["total"]].append(d)
    totais = sorted(por_total)
    base, resto = divmod(100, len(totais))
    piloto = []
    for idx, total in enumerate(totais):
        grupo = sorted(por_total[total], key=lambda d: d["linha"])
        k = min(len(grupo), base + (1 if idx < resto else 0))
        passo = len(grupo) / k
        escolhidas = [grupo[int(i * passo)] for i in range(k)]
        piloto.extend(escolhidas)
    piloto.sort(key=lambda d: (d["total"], d["linha"]))
    (DADOS / "piloto-100.json").write_text(json.dumps(
        {"descricao": "Piloto estratificado por total de dificuldade "
                      "(regra de melodia v2, acidentes por tipo), para "
                      "Albertino conferir se a ordem faz sentido musical.",
         "total": len(piloto),
         "por_faixa": dict(Counter(str(d["total"]) for d in piloto)),
         "musicas": [{"linha": d["linha"], "titulo": titulos[d["linha"]],
                      "total": d["total"], "perfil": d["perfil"]}
                     for d in piloto]},
        ensure_ascii=False, indent=1), encoding="utf-8")

    # relatório no terminal
    dist = Counter(d["total"] for d in dificuldade)
    print("total", len(dificuldade))
    print("distribuição por total:", dict(sorted(dist.items())))
    print("modalidades:", dict(resumo))
    print("auditoria:", contagens)
    print("linhas 2-10:")
    for d in dificuldade:
        if 2 <= d["linha"] <= 10:
            print(" ", d["linha"], titulos[d["linha"]], d["total"],
                  d["perfil"], "âmbito", d["ambito"], "notas", d["notas"],
                  "acid.tipos", d["acidentes_tipos"], "menor", d["menor_figura"])


if __name__ == "__main__":
    main()
