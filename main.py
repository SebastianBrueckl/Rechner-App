# Taschenrechner fuer ModOS (type: app)
# - Eingabe als Text-Ausdruck, Auswertung mit eigenem, sicherem Parser (kein eval!)
# - Wissenschaftliche Funktionen, Klammern, Prozent, Fakultaet, Ans, Verlauf
# - Einstellungen (DEG/RAD) und Verlauf werden in self.cfg gespeichert
import math
import re
import pygame
import modos_ui as ui
from modos_sdk import App

# ---------------------------------------------------------------- Parser ----

# Funktionen: Name -> (Winkel-Eingabe?, Winkel-Ausgabe?, Funktion)
FUNCS = ("sin", "cos", "tan", "asin", "acos", "atan", "ln", "log", "sqrt", "abs", "exp")
TOKEN_RE = re.compile(r"\s*(\d+\.?\d*(?:E[+-]?\d+)?|\.\d+(?:E[+-]?\d+)?|[A-Za-z]+|.)")


def tokenize(text):
    """Zerlegt den Ausdruck in (art, wert)-Tupel: num | name | op."""
    tokens = []
    pos = 0
    text = text.strip()
    while pos < len(text):
        m = TOKEN_RE.match(text, pos)
        if not m:
            break
        t = m.group(1)
        pos = m.end()
        if t[0].isdigit() or (t[0] == "." and len(t) > 1):
            tokens.append(("num", t))
        elif t[0].isalpha():
            tokens.append(("name", t))
        else:
            tokens.append(("op", t))
    return tokens


class Parser:
    """Rekursiver Abstiegsparser. Rangfolge: + - < * / < unaeres Minus < ^ < ! %"""

    def __init__(self, text, ans=0.0, deg=True):
        self.tok = tokenize(text)
        self.i = 0
        self.ans = ans
        self.deg = deg

    # --- Hilfen
    def peek(self):
        return self.tok[self.i] if self.i < len(self.tok) else (None, None)

    def take(self):
        t = self.peek()
        self.i += 1
        return t

    def is_op(self, *ops):
        k, v = self.peek()
        return k == "op" and v in ops

    # --- Grammatik
    def parse(self):
        if not self.tok:
            raise ValueError("Leer")
        v = self.expr()
        if self.i < len(self.tok):
            raise ValueError("Unerwartetes Zeichen")
        return v

    def expr(self):
        v = self.term()
        while self.is_op("+", "-"):
            op = self.take()[1]
            r = self.term()
            v = v + r if op == "+" else v - r
        return v

    def term(self):
        v = self.unary()
        while True:
            k, val = self.peek()
            if k == "op" and val in ("*", "/"):
                self.take()
                r = self.unary()
                if val == "*":
                    v = v * r
                else:
                    if r == 0:
                        raise ValueError("Division durch 0")
                    v = v / r
            elif k in ("num", "name") or (k == "op" and val == "("):
                # Implizite Multiplikation: 2pi, 3(4+1), 2sin(30)
                v = v * self.unary()
            else:
                return v

    def unary(self):
        if self.is_op("-"):
            self.take()
            return -self.unary()
        if self.is_op("+"):
            self.take()
            return self.unary()
        return self.power()

    def power(self):
        base = self.postfix()
        if self.is_op("^"):
            self.take()
            ex = self.unary()               # rechtsassoziativ, erlaubt 2^-3
            try:
                return math.pow(base, ex)
            except OverflowError:
                raise ValueError("Zahl zu gross")
            except ValueError:
                raise ValueError("Mathe-Fehler")
        return base

    def postfix(self):
        v = self.primary()
        while self.is_op("!", "%"):
            op = self.take()[1]
            if op == "%":
                v = v / 100.0
            else:
                if v < 0 or v != int(v) or v > 170:
                    raise ValueError("Fakultaet nur 0..170 ganzzahlig")
                v = float(math.factorial(int(v)))
        return v

    def primary(self):
        k, v = self.take()
        if k == "num":
            return float(v)
        if k == "op" and v == "(":
            r = self.expr()
            if not self.is_op(")"):
                raise ValueError("Klammer fehlt")
            self.take()
            return r
        if k == "name":
            if v == "pi":
                return math.pi
            if v == "e":
                return math.e
            if v == "Ans":
                return self.ans
            if v in FUNCS:
                if not self.is_op("("):
                    raise ValueError("Klammer fehlt")
                self.take()
                arg = self.expr()
                if not self.is_op(")"):
                    raise ValueError("Klammer fehlt")
                self.take()
                return self.func(v, arg)
            raise ValueError("Unbekannt: " + v)
        raise ValueError("Unvollstaendig")

    def func(self, name, x):
        try:
            if name in ("sin", "cos", "tan"):
                if self.deg:
                    if name == "tan" and abs(x % 180.0 - 90.0) < 1e-9:
                        raise ValueError("tan nicht definiert")
                    x = math.radians(x)
                return getattr(math, name)(x)
            if name in ("asin", "acos", "atan"):
                r = getattr(math, name)(x)
                return math.degrees(r) if self.deg else r
            if name == "ln":
                return math.log(x)
            if name == "log":
                return math.log10(x)
            if name == "sqrt":
                return math.sqrt(x)
            if name == "abs":
                return abs(x)
            if name == "exp":
                return math.exp(x)
        except OverflowError:
            raise ValueError("Zahl zu gross")
        except ValueError as ex:
            if str(ex).startswith("tan"):
                raise
            raise ValueError("Mathe-Fehler")
        raise ValueError("Unbekannt: " + name)


def evaluate(text, ans=0.0, deg=True):
    """Wertet einen Ausdruck aus; fehlende ')' am Ende werden automatisch ergaenzt."""
    opens, closes = text.count("("), text.count(")")
    if closes > opens:
        raise ValueError("Klammer fehlt")
    text = text + ")" * (opens - closes)
    v = Parser(text, ans, deg).parse()
    if isinstance(v, complex) or math.isnan(v) or math.isinf(v):
        raise ValueError("Mathe-Fehler")
    if abs(v) < 1e-12:                      # Rundungsrauschen, z.B. sin(180)
        v = 0.0
    return v


def fmt(v):
    """Zahl huebsch formatieren (max. 12 signifikante Stellen)."""
    if abs(v) < 1e15 and abs(v - round(v)) < 1e-9 * max(1.0, abs(v)):
        return str(int(round(v)))
    return ("%.12g" % v).replace("e+", "E").replace("e-", "E-")


# ------------------------------------------------------------------- App ----

BIN = "+-*/^"
POST = "!%"


class Main(App):
    def on_start(self, **kw):
        self.expr = ""                         # aktueller Ausdruck (ASCII)
        self.preview = ""                      # Vorschau des Ergebnisses
        self.error = ""
        self.fresh = False                     # True direkt nach "="
        self.deg = self.cfg.get("deg", True)
        self.ans = float(self.cfg.get("ans", 0.0))
        self.hist = list(self.cfg.get("history", []))
        self.buttons = []
        self.hist_rects = []
        self._size = None

    # ---- Eingabe-Logik ----
    def press(self, t):
        self.error = ""
        if self.fresh:                         # nach "=": Ergebnis weiterverwenden oder neu starten
            self.expr = "Ans" if (t in BIN or t in POST) else ""
            self.fresh = False
        e = self.expr
        if len(e) > 80 and t != "DEL":
            return
        if t == ".":
            m = re.search(r"[0-9.]*$", e)
            if "." in m.group(0):
                return
            e += "." if m.group(0) else "0."
        elif t in BIN:
            if not e:
                if t != "-":
                    return
                e = "-"
            elif e[-1] in BIN:
                if t == "-" and e[-1] in "*/^":
                    e += t                      # 2*-3 erlauben
                else:
                    e = e[:-1] + t              # Operator ersetzen
            elif e[-1] == "(":
                if t == "-":
                    e += t
            else:
                e += t
        elif t in POST:
            if e and (e[-1].isalnum() or e[-1] in ")!%"):
                e += t
        elif t == "inv":
            e += "1/("
        else:
            e += t
        self.expr = e
        self.recalc()

    def insert_value(self, text):
        """Fuegt eine Zahl (z.B. aus dem Verlauf) ein; negative Zahlen in Klammern."""
        if self.fresh:
            self.expr = ""
            self.fresh = False
        self.expr += "(" + text + ")" if text.startswith("-") else text
        self.recalc()

    def delete(self):
        self.error = ""
        if self.fresh:
            self.clear()
            return
        m = re.search(r"(?:[a-z]+\(|Ans|pi|e)$", self.expr)
        self.expr = self.expr[:-len(m.group(0))] if m else self.expr[:-1]
        self.recalc()

    def clear(self):
        self.expr, self.preview, self.error, self.fresh = "", "", "", False

    def recalc(self):
        """Live-Vorschau; Fehler werden still ignoriert."""
        self.preview = ""
        if not self.expr:
            return
        try:
            r = fmt(evaluate(self.expr, self.ans, self.deg))
            if r != self.expr:
                self.preview = r
        except Exception:
            pass

    def equals(self):
        if not self.expr or self.fresh:
            return
        try:
            v = evaluate(self.expr, self.ans, self.deg)
        except ValueError as ex:
            self.error = str(ex)
            return
        except Exception:
            self.error = "Fehler"
            return
        res = fmt(v)
        self.hist.insert(0, [self.expr, res])
        self.hist = self.hist[:20]
        self.ans = v
        self.preview = res
        self.fresh = True
        self.cfg["history"], self.cfg["ans"] = self.hist, v
        self.save()

    def toggle_deg(self):
        self.deg = not self.deg
        self.cfg["deg"] = self.deg
        self.save()
        self._size = None                      # Tasten neu aufbauen (Beschriftung)
        self.recalc()

    # ---- Tastenfeld ----
    def build_keys(self, w, h):
        """8 Spalten x 5 Zeilen: links wissenschaftlich, rechts Grundrechenarten."""
        top = 8 + 62 + 6                       # unter dem Display
        gap = 6
        cw = (w - 16 - 7 * gap) // 8
        ch = (h - top - 8 - 4 * gap) // 5
        P = self.press
        keys = [
            # (Label, Aktion, Art)
            [("DEG" if self.deg else "RAD", self.toggle_deg, "panel"), ("sin", lambda: P("sin("), "panel"),
             ("cos", lambda: P("cos("), "panel"), ("tan", lambda: P("tan("), "panel"),
             ("C", self.clear, "danger"), ("DEL", self.delete, "danger"),
             ("%", lambda: P("%"), "accent"), ("/", lambda: P("/"), "accent")],
            [("ln", lambda: P("ln("), "panel"), ("log", lambda: P("log("), "panel"),
             ("sqrt", lambda: P("sqrt("), "panel"), ("x^2", lambda: (P("^"), P("2")), "panel"),
             ("7", lambda: P("7"), "panel"), ("8", lambda: P("8"), "panel"),
             ("9", lambda: P("9"), "panel"), ("x", lambda: P("*"), "accent")],
            [("pi", lambda: P("pi"), "panel"), ("e", lambda: P("e"), "panel"),
             ("(", lambda: P("("), "panel"), (")", lambda: P(")"), "panel"),
             ("4", lambda: P("4"), "panel"), ("5", lambda: P("5"), "panel"),
             ("6", lambda: P("6"), "panel"), ("-", lambda: P("-"), "accent")],
            [("x^y", lambda: P("^"), "panel"), ("n!", lambda: P("!"), "panel"),
             ("Ans", lambda: P("Ans"), "panel"), ("1/x", lambda: P("inv"), "panel"),
             ("1", lambda: P("1"), "panel"), ("2", lambda: P("2"), "panel"),
             ("3", lambda: P("3"), "panel"), ("+", lambda: P("+"), "accent")],
            [("asin", lambda: P("asin("), "panel"), ("acos", lambda: P("acos("), "panel"),
             ("atan", lambda: P("atan("), "panel"), ("exp", lambda: P("exp("), "panel"),
             ("0", lambda: P("0"), "panel"), ("00", lambda: P("00"), "panel"),
             (".", lambda: P("."), "panel"), ("=", self.equals, "ok")],
        ]
        self.buttons = []
        for r, row in enumerate(keys):
            for c, (label, fn, kind) in enumerate(row):
                rect = (8 + c * (cw + gap), top + r * (ch + gap), cw, ch)
                self.buttons.append(ui.Button(rect, label, fn, kind=kind, sz=20))
        self._size = (w, h)

    # ---- Frame ----
    def event(self, e):
        for b in self.buttons:
            if b.event(e):
                return
        # Tipp auf einen Verlaufseintrag -> Ergebnis einfuegen
        if e.type == pygame.MOUSEBUTTONUP and getattr(e, "button", 1) == 1:
            for rect, entry in self.hist_rects:
                if rect.collidepoint(e.pos):
                    self.insert_value(entry[1])
                    return

    def draw(self, surf):
        th = self.core.theme
        w, h = surf.get_size()
        if self._size != (w, h):
            self.build_keys(w, h)

        # Display
        d = pygame.Rect(8, 8, w - 16, 62)
        pygame.draw.rect(surf, th["panel"], d, border_radius=8)
        pygame.draw.rect(surf, th["dim"], d, 1, border_radius=8)

        shown = (self.expr or "0").replace("*", "x")
        if len(shown) > 26:
            shown = ".." + shown[-24:]
        ui.text(surf, shown, (d.x + 12, d.y + 6), 30, th["fg"])

        if self.error:
            ui.text(surf, self.error, (d.x + 12, d.y + 38), 20, th["danger"])
        elif self.preview:
            col = th["ok"] if self.fresh else th["dim"]
            ui.text(surf, "= " + self.preview, (d.x + 12, d.y + 38), 22, col)

        # Verlauf (letzte 3 Eintraege, antippbar)
        self.hist_rects = []
        hx = d.right - 270
        pygame.draw.line(surf, th["dim"], (hx - 8, d.y + 6), (hx - 8, d.bottom - 6))
        for i, entry in enumerate(self.hist[:3]):
            txt = entry[0].replace("*", "x")
            if len(txt) > 14:
                txt = ".." + txt[-12:]
            r = pygame.Rect(hx, d.y + 4 + i * 18, 260, 18)
            ui.text(surf, txt + " = " + entry[1], (r.right - 4, r.y + 1), 15,
                    th["dim"], anchor="topright", maxw=250)
            self.hist_rects.append((r, entry))

        for b in self.buttons:
            b.draw(surf, th)
