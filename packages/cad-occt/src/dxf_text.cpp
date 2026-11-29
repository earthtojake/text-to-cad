// dxf_text.cpp: text, laid out by the metrics the core carries (dxf_tables.inc: DejaVu Sans's advances, the font
// ezdxf measures in where a machine has no other), so a drawing's text is placed the same on every machine; who draws
// it sets each string in the face it names, at its cap height, stretched along its baseline to its `width`.
//   - TEXT, ATTRIB (and ATTDEF outside a block, its tag): its %%-codes, its alignment (the 15 of DXF, ALIGNED and FIT
//     stretched between their two points), width factor, oblique angle, rotation, mirroring, OCS; placed as ezdxf
//     places it (simplified_text_chunks): an alignment's vertical anchor by the font's cap height, x-height and
//     descender.
//   - MTEXT: its paragraphs and its formatting codes (height, width factor, oblique, tracking ignored, colour, font,
//     bold and italic, under-, over- and strike-through lines, stacked fractions, paragraph alignment), its words
//     wrapped at its column's width, lines 5/3 of their cap height apart times its spacing factor, the block placed by
//     its attachment point, turned by its direction; a background fill in a colour of its own. A run of one format
//     on a line is one string (a MTEXT without codes: a string per line, as ezdxf sets it).
#include <algorithm>
#include <cctype>
#include <cmath>
#include <cstdlib>
#include <cstring>

#include "dxf.hpp"

namespace vc::dxf {

namespace {
struct MetricRun {
  uint32_t first;
  uint16_t count;
  const uint16_t* advances;
};
struct CodePage {
  int page;
  const uint16_t* map;
};
#include "dxf_tables.inc"

constexpr double PI = 3.14159265358979323846;
const double X_HEIGHT = (double)METRIC_X / METRIC_CAP;           // of the cap height
const double DESCENDER = (double)METRIC_DESCENDER / METRIC_CAP;  // of the cap height
constexpr double LINE_SPACING = 5.0 / 3.0;                       // MTEXT's baselines apart, in cap heights
constexpr double MIN_HEIGHT = 1e-9;
const std::string DEFAULT_FAMILY = "DejaVu Sans";

std::string upper(std::string text) {
  for (char& ch : text) ch = (char)std::toupper((unsigned char)ch);
  return text;
}
std::string lower(std::string text) {
  for (char& ch : text) ch = (char)std::tolower((unsigned char)ch);
  return text;
}
std::string trim(const std::string& text) {
  size_t a = 0, b = text.size();
  while (a < b && std::isspace((unsigned char)text[a])) ++a;
  while (b > a && std::isspace((unsigned char)text[b - 1])) --b;
  return text.substr(a, b - a);
}

void append_utf8(std::string& out, uint32_t code) {
  if (code < 0x80) {
    out += (char)code;
  } else if (code < 0x800) {
    out += (char)(0xC0 | (code >> 6));
    out += (char)(0x80 | (code & 0x3F));
  } else if (code < 0x10000) {
    out += (char)(0xE0 | (code >> 12));
    out += (char)(0x80 | ((code >> 6) & 0x3F));
    out += (char)(0x80 | (code & 0x3F));
  } else {
    out += (char)(0xF0 | (code >> 18));
    out += (char)(0x80 | ((code >> 12) & 0x3F));
    out += (char)(0x80 | ((code >> 6) & 0x3F));
    out += (char)(0x80 | (code & 0x3F));
  }
}

// The code point at `i` of a UTF-8 string (`i` moved past it); U+FFFD for a byte that starts no sequence.
uint32_t next_code(const std::string& s, size_t& i) {
  unsigned char c = (unsigned char)s[i++];
  if (c < 0x80) return c;
  int more = c >= 0xF0 ? 3 : c >= 0xE0 ? 2 : c >= 0xC0 ? 1 : 0;
  if (!more) return 0xFFFD;
  uint32_t code = c & (0x3F >> more);
  for (int k = 0; k < more && i < s.size(); ++k) code = (code << 6) | ((unsigned char)s[i++] & 0x3F);
  return code;
}

double advance_of(uint32_t code, bool bold) {
  const MetricRun* runs = bold ? BOLD : REGULAR;
  const size_t count = bold ? sizeof BOLD / sizeof BOLD[0] : sizeof REGULAR / sizeof REGULAR[0];
  for (size_t r = 0; r < count; ++r) {
    if (code >= runs[r].first && code < runs[r].first + runs[r].count) {
      uint16_t a = runs[r].advances[code - runs[r].first];
      if (a != METRIC_MISSING) return a;
      break;
    }
  }
  if (code < 0x20) return 0;
  return METRIC_EM;  // a character the table lacks: a full em
}

bool blank(const std::string& s) {
  for (char ch : s)
    if (!std::isspace((unsigned char)ch)) return false;
  return true;
}

// \U+XXXX (and \M+NXXXX, a multi-byte character of an old code page, which no table here decodes: U+FFFD).
std::string unicode_escapes(const std::string& s) {
  if (s.find("\\U+") == std::string::npos && s.find("\\u+") == std::string::npos && s.find("\\M+") == std::string::npos)
    return s;
  std::string out;
  for (size_t i = 0; i < s.size();) {
    if (s[i] == '\\' && i + 6 < s.size() + 0 && (s[i + 1] == 'U' || s[i + 1] == 'u') && s[i + 2] == '+' &&
        i + 7 <= s.size()) {
      bool hex = true;
      for (int k = 3; k < 7; ++k) hex = hex && std::isxdigit((unsigned char)s[i + k]);
      if (hex) {
        append_utf8(out, (uint32_t)std::strtoul(s.substr(i + 3, 4).c_str(), nullptr, 16));
        i += 7;
        continue;
      }
    }
    if (s[i] == '\\' && i + 8 <= s.size() && (s[i + 1] == 'M' || s[i + 1] == 'm') && s[i + 2] == '+') {
      append_utf8(out, 0xFFFD);
      i += 8;
      continue;
    }
    out += s[i++];
  }
  return out;
}

// Caret notation (^J a line feed, ^I a tab, "^ " a caret), as ezdxf's caret_decode.
std::string caret(const std::string& s) {
  if (s.find('^') == std::string::npos) return s;
  std::string out;
  for (size_t i = 0; i < s.size(); ++i) {
    if (s[i] == '^' && i + 1 < s.size()) {
      const char c = s[i + 1];
      if (c == ' ') { out += '^'; ++i; continue; }
      if (c >= '@' && c <= '_') { out += (char)(c - '@'); ++i; continue; }
    }
    out += s[i];
  }
  return out;
}

const char* special(char code) {
  switch (std::tolower((unsigned char)code)) {
    case 'c': return "\xC3\x98";  // Ø
    case 'd': return "\xC2\xB0";  // °
    case 'p': return "\xC2\xB1";  // ±
    default: return nullptr;
  }
}

Font font_of(const Drawer& d, const std::string& style_name, bool* bold_out = nullptr) {
  Font f;
  f.family = DEFAULT_FAMILY;
  auto found = d.file.styles.find(upper(trim(style_name.empty() ? "STANDARD" : style_name)));
  if (found == d.file.styles.end()) found = d.file.styles.find("STANDARD");
  if (found != d.file.styles.end()) {
    const Style& s = found->second;
    if (!s.family.empty()) {
      f.family = s.family;
    } else {
      // A TrueType file by its family: its name without its extension (arial.ttf, Arial); a shape font's (.shx)
      // glyphs are no browser's, so its text is set in the default face.
      std::string file = s.font;
      size_t slash = file.find_last_of("/\\");
      if (slash != std::string::npos) file = file.substr(slash + 1);
      std::string l = lower(file);
      if (l.size() > 4 && (l.substr(l.size() - 4) == ".ttf" || l.substr(l.size() - 4) == ".otf" ||
                           l.substr(l.size() - 4) == ".ttc")) {
        std::string stem = file.substr(0, file.size() - 4);
        static const struct { const char* file; const char* family; } KNOWN[] = {
            {"arial", "Arial"}, {"arialbd", "Arial"}, {"times", "Times New Roman"}, {"cour", "Courier New"},
            {"calibri", "Calibri"}, {"verdana", "Verdana"}, {"tahoma", "Tahoma"}, {"isocpeur", "ISOCPEUR"},
            {"simplex", "Simplex"}, {"romans", "Romans"}, {"segoeui", "Segoe UI"}, {"dejavusans", "DejaVu Sans"}};
        f.family = stem;
        for (auto& k : KNOWN)
          if (lower(stem) == k.file) f.family = k.family;
      }
    }
    if (s.bold) f.weight = 700;
    f.italic = s.italic;
  }
  if (bold_out) *bold_out = f.weight >= 600;
  return f;
}

const Style* style_of(const Drawer& d, const std::string& name) {
  auto found = d.file.styles.find(upper(trim(name.empty() ? "STANDARD" : name)));
  return found == d.file.styles.end() ? nullptr : &found->second;
}

// A string in its own space (baseline left at the origin, y up), placed by `m` (3D) and projected: the payload's
// [a, b, c, d, e, f].
void affine(const Mat& m, double out[6]) {
  out[0] = m.m[0][0];
  out[1] = m.m[1][0];
  out[2] = m.m[0][1];
  out[3] = m.m[1][1];
  out[4] = m.m[0][3];
  out[5] = m.m[1][3];
}

Mat shear(double oblique_degrees) {
  Mat s;
  if (std::fabs(oblique_degrees) > 1e-3) s.m[0][1] = std::tan(oblique_degrees * PI / 180);
  return s;
}

}  // namespace

int codepage_unicode(int page, unsigned char byte) {
  for (const CodePage& p : CODEPAGES)
    if (p.page == page) return byte < 0x80 ? byte : p.map[byte - 0x80];
  return -1;
}

double measure(const std::string& utf8, bool bold) {
  double total = 0;
  for (size_t i = 0; i < utf8.size();) total += advance_of(next_code(utf8, i), bold);
  return total / (bold ? METRIC_BOLD_CAP : METRIC_CAP);
}

std::string plain_text(const std::string& raw, bool* underline, bool* overline) {
  // ezdxf's plain_text: caret codes, %%c, %%d and %%p as their characters, %%k, %%o and %%u (formatting codes
  // a TEXT does not draw) left out, \U+ escapes; line breaks as spaces.
  std::string s = unicode_escapes(caret(raw));
  std::string out;
  for (size_t i = 0; i < s.size(); ++i) {
    if (s[i] == '%' && i + 2 < s.size() && s[i + 1] == '%') {
      if (const char* letter = special(s[i + 2])) {
        out += letter;
        i += 2;
        continue;
      }
      const char c = (char)std::tolower((unsigned char)s[i + 2]);
      if (c == 'k' || c == 'o' || c == 'u') {
        if (c == 'u' && underline) *underline = !*underline;
        if (c == 'o' && overline) *overline = !*overline;
        i += 2;
        continue;
      }
      if (s[i + 2] == '%') {
        out += '%';
        i += 2;
        continue;
      }
    }
    out += s[i] == '\n' || s[i] == '\r' || s[i] == '\t' ? ' ' : s[i];
  }
  return out;
}

void draw_text(Drawer& d, const Entity& e, const Context& c, const Pen& pen) {
  // TEXT, ATTRIB and (outside a block) ATTDEF.
  const double height = e.num(40, 1.0);
  if (!(height >= MIN_HEIGHT)) {
    d.count(e.kind + " of no height");
    return;
  }
  const V3 extrusion{e.num(210, 0), e.num(220, 0), e.num(230, 1)};
  if (std::fabs(extrusion.x) > 1e-9 || std::fabs(extrusion.y) > 1e-9) {
    d.count(e.kind + " in a plane not parallel to the drawing's");
    return;
  }
  if (e.kind == "ATTRIB" && e.whole > e.count && e.tags[e.count].code == 101) d.count("ATTRIB of several lines (drawn as one)");
  std::string text = plain_text(e.kind == "ATTDEF" ? e.text(2) : e.text(1));
  if (text.empty() || blank(text)) return;
  const Style* style = style_of(d, e.text(7));
  bool bold = false;
  const Font font = font_of(d, e.text(7), &bold);
  const double natural = measure(text, bold) * height;
  // Its alignment: 72 (horizontal) and 73 (74 for an attribute) vertical, as ezdxf maps them.
  const long h = e.integer(72, 0), v = e.integer(e.kind == "TEXT" ? 73 : 74, 0);
  enum { LEFT, CENTER, RIGHT } ha = LEFT;
  enum { BASELINE, BOTTOM, MIDDLE_LOWER, MIDDLE_UPPER, TOP } va = BASELINE;
  bool aligned = false, fit = false;
  if (h == 3) { aligned = true; ha = CENTER; }
  else if (h == 5) { fit = true; ha = CENTER; }
  else if (h == 4) { ha = CENTER; va = MIDDLE_LOWER; }
  else {
    ha = h == 1 ? CENTER : h == 2 ? RIGHT : LEFT;
    va = v == 1 ? BOTTOM : v == 2 ? MIDDLE_UPPER : v == 3 ? TOP : BASELINE;
  }
  const bool left_baseline = ha == LEFT && va == BASELINE && !aligned && !fit;
  const V3 p1{e.num(10, 0), e.num(20, 0), e.num(30, 0)};
  const V3 p2 = e.has(11) ? V3{e.num(11, 0), e.num(21, 0), e.num(31, 0)} : p1;
  V3 insert = left_baseline ? p1 : (aligned || fit) ? (p1 + p2) * 0.5 : p2;
  double rotation = e.num(50, 0) * PI / 180;
  if ((aligned || fit) && length(p2 - p1) > 1e-12) rotation = std::atan2(p2.y - p1.y, p2.x - p1.x);
  double sx = e.num(41, 1.0), sy = 1.0;
  if (sx == 0) sx = 1;
  if ((aligned || fit) && natural > 1e-9) {
    const double stretch = length(p2 - p1) / natural;
    sx = stretch;
    if (aligned) sy = stretch;
  }
  const long generation = e.integer(71, style ? style->generation : 0);
  if (generation & 2) sx *= -1;
  if (generation & 4) sy *= -1;
  const double zsign = extrusion.z < 0 ? -1 : 1;
  sx *= zsign;
  // The anchor in the string's space (its baseline at y = 0).
  const double ax = ha == LEFT ? 0 : ha == CENTER ? natural / 2 : natural;
  const double ay = va == TOP ? height : va == MIDDLE_LOWER ? X_HEIGHT * height / 2
                  : va == MIDDLE_UPPER ? height / 2 : va == BOTTOM ? -DESCENDER * height : 0;
  // Into the WCS: its OCS's insertion point, turned about the extrusion (a negative one turns the other way).
  const Mat ocs = Mat::ocs(extrusion);
  const V3 wcs = ocs.apply(insert);
  const double oblique = e.num(51, style ? style->oblique : 0.0);
  const Mat m = c.place * Mat::translate(wcs) * Mat::rotate_z(zsign * rotation) * Mat::scale(sx, sy, 1) *
                shear(oblique) * Mat::translate({-ax, -ay, 0});
  double t[6];
  affine(m, t);
  d.text(c, pen, text, font, height, natural, t);
}

// --- MTEXT ------------------------------------------------------------------------------------------------------

namespace {

struct Format {
  double height = 1, width = 1, oblique = 0;
  int color = DEFAULT_PEN;
  Font font;
  bool bold = false;
  bool underline = false, overline = false, strike = false;
  bool operator==(const Format& o) const {
    return height == o.height && width == o.width && oblique == o.oblique && color == o.color &&
           !(font < o.font) && !(o.font < font) && bold == o.bold && underline == o.underline &&
           overline == o.overline && strike == o.strike;
  }
};

// A piece of a paragraph: a word (no spaces), a run of spaces, or a stacked pair.
struct Piece {
  enum { WORD, SPACE, STACK } kind = WORD;
  std::string text, bottom;  // a stack's top and bottom
  char stacking = '/';
  Format format;
  double width = 0;
};

struct Paragraph {
  std::vector<Piece> pieces;
  int align = -1;  // \pq: 0 left, 1 centre, 2 right; -1 the attachment's
};

double width_of(const std::string& text, const Format& f) { return measure(text, f.bold) * f.height * f.width; }

// MTEXT's content as paragraphs of pieces, its codes applied (ezdxf's MTextParser, what it draws).
std::vector<Paragraph> parse(const Drawer& d, const std::string& raw, const Format& base, int by_block, int by_layer,
                             bool& complex) {
  std::string s = unicode_escapes(caret(raw));
  std::vector<Paragraph> out(1);
  std::vector<Format> stack;
  Format f = base;
  std::string word;
  auto flush = [&] {
    if (word.empty()) return;
    Piece p;
    p.kind = Piece::WORD;
    p.text = word;
    p.format = f;
    out.back().pieces.push_back(p);
    word.clear();
  };
  auto space = [&](const std::string& what) {
    flush();
    Piece p;
    p.kind = Piece::SPACE;
    p.text = what;
    p.format = f;
    out.back().pieces.push_back(p);
  };
  auto argument = [&](size_t& i) {  // up to ";"
    size_t end = s.find(';', i);
    std::string a = s.substr(i, end == std::string::npos ? std::string::npos : end - i);
    i = end == std::string::npos ? s.size() : end + 1;
    return a;
  };
  auto relative = [](const std::string& a, double current) {
    std::string v = trim(a);
    bool times = !v.empty() && (v.back() == 'x' || v.back() == 'X');
    if (times) v.pop_back();
    double x = std::atof(v.c_str());
    if (!(x > 0)) return current;
    return times ? current * x : x;
  };
  for (size_t i = 0; i < s.size();) {
    const char ch = s[i];
    if (ch == '\\' && i + 1 < s.size()) {
      const char code = s[i + 1];
      i += 2;
      switch (code) {
        case 'P': case 'X': case 'N':
          flush();
          out.emplace_back();
          if (code == 'N') complex = true;
          continue;
        case '~': space(" "); out.back().pieces.back().kind = Piece::WORD; continue;  // no break
        case '\\': case '{': case '}': word += code; continue;
        case 'L': flush(); f.underline = true; complex = true; continue;
        case 'l': flush(); f.underline = false; complex = true; continue;
        case 'O': flush(); f.overline = true; complex = true; continue;
        case 'o': flush(); f.overline = false; complex = true; continue;
        case 'K': flush(); f.strike = true; complex = true; continue;
        case 'k': flush(); f.strike = false; complex = true; continue;
        case 'H': flush(); f.height = relative(argument(i), f.height); complex = true; continue;
        case 'W': flush(); f.width = relative(argument(i), f.width); complex = true; continue;
        case 'Q': flush(); f.oblique = std::atof(argument(i).c_str()); complex = true; continue;
        case 'T': case 'A': argument(i); complex = true; continue;
        case 'C': {
          flush();
          long aci = std::atol(argument(i).c_str());
          f.color = aci == 0 ? by_block : aci == 256 ? by_layer : aci_rgb((int)std::labs(aci));
          complex = true;
          continue;
        }
        case 'c': {
          flush();
          // A true colour, written blue, green, red (ezdxf's parse_rgb_color).
          unsigned long v = std::strtoul(argument(i).c_str(), nullptr, 10) & 0xFFFFFFul;
          f.color = (int)(((v & 0xFF) << 16) | (v & 0xFF00) | ((v >> 16) & 0xFF));
          complex = true;
          continue;
        }
        case 'f': case 'F': {
          flush();
          std::string a = argument(i);
          std::string family = a.substr(0, a.find('|'));
          bool bold = false, italic = false;
          size_t at = 0;
          while ((at = a.find('|', at)) != std::string::npos) {
            ++at;
            if (at < a.size() && a[at] == 'b') bold = a.compare(at, 2, "b1") == 0;
            if (at < a.size() && a[at] == 'i') italic = a.compare(at, 2, "i1") == 0;
          }
          if (code == 'f' && !trim(family).empty()) f.font.family = trim(family);
          if (code == 'F') {
            std::string l = lower(family);
            if (l.size() > 4 && (l.substr(l.size() - 4) == ".ttf" || l.substr(l.size() - 4) == ".otf"))
              f.font.family = family.substr(0, family.size() - 4);
            else
              f.font.family = DEFAULT_FAMILY;
          }
          f.font.weight = bold ? 700 : 400;
          f.font.italic = italic;
          f.bold = bold;
          complex = true;
          continue;
        }
        case 'p': {
          flush();
          std::string a = argument(i);
          size_t q = a.find('q');
          if (q != std::string::npos && q + 1 < a.size()) {
            const char al = a[q + 1];
            out.back().align = al == 'c' ? 1 : al == 'r' ? 2 : al == 'l' || al == 'j' || al == 'd' ? 0 : -1;
          }
          complex = true;
          continue;
        }
        case 'S': {
          flush();
          std::string a = argument(i);
          size_t sep = a.find_first_of("^/#");
          Piece p;
          p.kind = Piece::STACK;
          p.format = f;
          if (sep == std::string::npos) {
            p.text = a;
            p.stacking = '^';
          } else {
            p.text = a.substr(0, sep);
            p.bottom = a.substr(sep + 1);
            p.stacking = a[sep];
            if (!p.bottom.empty() && p.bottom[0] == ' ' && p.stacking == '^') p.bottom = p.bottom.substr(1);
          }
          // Unescaped: \\ and the stack's own separators written \^, \/, \#.
          for (std::string* part : {&p.text, &p.bottom}) {
            std::string u;
            for (size_t k = 0; k < part->size(); ++k) {
              if ((*part)[k] == '\\' && k + 1 < part->size()) ++k;
              u += (*part)[k];
            }
            *part = u;
          }
          out.back().pieces.push_back(p);
          complex = true;
          continue;
        }
        default:
          // An unknown code is the character itself, as ezdxf takes it.
          word += code;
          continue;
      }
    }
    if (ch == '{') { flush(); stack.push_back(f); ++i; complex = true; continue; }
    if (ch == '}') { flush(); if (!stack.empty()) { f = stack.back(); stack.pop_back(); } ++i; continue; }
    if (ch == '\n' || ch == '\r') { flush(); out.emplace_back(); ++i; continue; }
    if (ch == ' ' || ch == '\t') { space(" "); ++i; continue; }
    if (ch == '%' && i + 2 < s.size() && s[i + 1] == '%') {
      if (const char* letter = special(s[i + 2])) { word += letter; i += 3; continue; }
      if (s[i + 2] == '%') { word += '%'; i += 3; continue; }
    }
    word += ch;
    ++i;
  }
  flush();
  (void)d;
  return out;
}

struct Line {
  std::vector<Piece> pieces;
  double width = 0, cap = 0;
  int align = 0;
};

}  // namespace

void layout_mtext(Drawer& d, const Context& c, const Pen& pen, const MText& mt, const Mat& frame) {
  // `frame` places the text's insertion point and direction (both already in it) into the world.
  const double height = mt.height;
  if (!(height >= MIN_HEIGHT)) {
    d.count("MTEXT of no height");
    return;
  }
  const Style* style = style_of(d, mt.style);
  Format base;
  base.height = height;
  base.width = style ? (style->width > 0 ? style->width : 1) : 1;
  base.oblique = style ? style->oblique : 0;
  base.color = pen.color;
  base.font = font_of(d, mt.style, &base.bold);
  bool complex = base.width != 1 || base.oblique != 0;
  const int by_layer = d.layer_color(pen.layer);
  std::vector<Paragraph> paragraphs = parse(d, mt.content, base, pen.color, by_layer, complex);
  const double column = mt.width > 1e-9 ? mt.width : 0;
  const int attachment = mt.attachment >= 1 && mt.attachment <= 9 ? mt.attachment : 1;
  const int halign = (attachment - 1) % 3;  // 0 left, 1 centre, 2 right
  const int valign = (attachment - 1) / 3;  // 0 top, 1 middle, 2 bottom
  // Words into lines: a word that would pass the column's width begins a line (where the line has one already);
  // spaces at a line's end are no part of its width, and a wrapped line starts at its first word.
  std::vector<Line> lines;
  for (Paragraph& p : paragraphs) {
    Line line;
    line.align = p.align >= 0 ? p.align : halign;
    double width = 0;
    bool wrapped = false;
    auto finish = [&] {
      while (!line.pieces.empty() && line.pieces.back().kind == Piece::SPACE) line.pieces.pop_back();
      double w = 0, cap = 0;
      for (Piece& q : line.pieces) {
        w += q.width;
        cap = std::max(cap, q.format.height);
      }
      line.width = w;
      line.cap = cap > 0 ? cap : height;
      lines.push_back(line);
      line.pieces.clear();
      width = 0;
    };
    for (Piece& q : p.pieces) {
      if (q.kind == Piece::STACK) {
        Format small = q.format;
        small.height *= q.stacking == '#' ? 1.0 : 0.7;
        q.width = q.stacking == '#' ? width_of(q.text + "/" + q.bottom, q.format)
                                    : std::max(width_of(q.text, small), width_of(q.bottom, small));
      } else {
        q.width = width_of(q.text, q.format);
      }
      if (q.kind == Piece::SPACE) {
        if (line.pieces.empty() && wrapped) continue;
        line.pieces.push_back(q);
        width += q.width;
        continue;
      }
      if (column > 0 && !line.pieces.empty() && width + q.width > column) {
        double trailing = 0;
        for (size_t k = line.pieces.size(); k-- > 0 && line.pieces[k].kind == Piece::SPACE;) trailing += line.pieces[k].width;
        (void)trailing;
        finish();
        wrapped = true;
      }
      line.pieces.push_back(q);
      width += q.width;
    }
    finish();
  }
  // An MTEXT of nothing but spaces draws nothing.
  bool any = false;
  for (const Line& l : lines)
    for (const Piece& q : l.pieces) any = any || q.kind != Piece::SPACE;
  if (!any) return;
  // Baselines from the top: the first a cap height down, each next 5/3 of its cap height times the spacing factor.
  std::vector<double> ys;
  double y = 0;
  for (size_t k = 0; k < lines.size(); ++k) {
    y -= k == 0 ? lines[k].cap : lines[k].cap * LINE_SPACING * mt.spacing;
    ys.push_back(y);
  }
  double box = column;
  if (box <= 0)
    for (const Line& l : lines) box = std::max(box, l.width);
  const double anchor_x = halign == 0 ? 0 : halign == 1 ? box / 2 : box;
  const double first_top = ys[0] + lines[0].cap;
  const double last = ys.back();
  // ezdxf's _apply_alignment: top; the middle between the first line's x-height top and the last baseline (MTEXT's
  // middle is a lower-case centre); the last baseline less the descender.
  const double anchor_y = valign == 0 ? 0 : valign == 1 ? (ys[0] + X_HEIGHT * lines[0].cap + last) / 2
                                                         : last - DESCENDER * lines.back().cap;
  (void)first_top;
  // Into the world: the frame (insertion point, direction), its plane's mirroring, the anchor at the origin.
  const V3 dir = unit(mt.direction);
  const double angle = std::atan2(dir.y, dir.x);
  const Mat place = frame * Mat::translate(mt.insert) * Mat::rotate_z(angle) * Mat::scale(1, mt.ysign, 1) *
                    Mat::translate({-anchor_x, -anchor_y, 0});
  for (size_t k = 0; k < lines.size(); ++k) {
    const Line& l = lines[k];
    double x = l.align == 0 ? 0 : l.align == 1 ? (box - l.width) / 2 : box - l.width;
    // Pieces of one format run together, a space between words included.
    size_t a = 0;
    while (a < l.pieces.size()) {
      const Piece& q = l.pieces[a];
      if (q.kind == Piece::STACK) {
        Format small = q.format;
        Pen p = pen;
        p.color = q.format.color;
        p.pattern.clear();
        if (q.stacking == '#') {
          const std::string all = q.text + "/" + q.bottom;
          const double w = measure(all, q.format.bold) * q.format.height;
          double t[6];
          affine(place * Mat::translate({x, ys[k], 0}) * Mat::scale(q.format.width, 1, 1) * shear(q.format.oblique), t);
          d.text(c, p, all, q.format.font, q.format.height, w, t);
        } else {
          small.height *= 0.7;
          const double top_w = width_of(q.text, small), bottom_w = width_of(q.bottom, small);
          const double centre = x + q.width / 2;
          const double top_y = ys[k] + q.format.height * 0.5, bottom_y = ys[k] - q.format.height * 0.35;
          for (int part = 0; part < 2; ++part) {
            const std::string& str = part == 0 ? q.text : q.bottom;
            if (str.empty() || blank(str)) continue;
            const double w = part == 0 ? top_w : bottom_w;
            double t[6];
            affine(place * Mat::translate({centre - w / 2, part == 0 ? top_y : bottom_y, 0}) *
                       Mat::scale(small.width, 1, 1) * shear(small.oblique),
                   t);
            d.text(c, p, str, small.font, small.height, measure(str, small.bold) * small.height, t);
          }
          if (q.stacking == '/') {
            Curve bar;
            const double bar_y = ys[k] + q.format.height * 0.4;
            bar.start({x, bar_y, 0});
            bar.line({x + q.width, bar_y, 0});
            d.stroke(c, p, bar, place, true);
          }
        }
        x += q.width;
        ++a;
        continue;
      }
      // A run: words and spaces of the same format, ending before a stack or another format.
      size_t b = a;
      std::string text;
      double run_width = 0;
      while (b < l.pieces.size() && l.pieces[b].kind != Piece::STACK && l.pieces[b].format == q.format) {
        text += l.pieces[b].text;
        run_width += l.pieces[b].width;
        ++b;
      }
      Pen p = pen;
      p.color = q.format.color;
      p.pattern.clear();
      // A run's leading spaces move it on; its own string starts at its first character that draws.
      size_t lead = 0;
      while (lead < text.size() && text[lead] == ' ') ++lead;
      const double lead_width = width_of(text.substr(0, lead), q.format);
      std::string shown = text.substr(lead);
      while (!shown.empty() && shown.back() == ' ') shown.pop_back();
      if (!shown.empty()) {
        const double natural = measure(shown, q.format.bold) * q.format.height;
        double t[6];
        affine(place * Mat::translate({x + lead_width, ys[k], 0}) * Mat::scale(q.format.width, 1, 1) *
                   shear(q.format.oblique),
               t);
        d.text(c, p, shown, q.format.font, q.format.height, natural, t);
        const double h = q.format.height;
        auto rule = [&](double ry) {
          Curve r;
          r.start({x + lead_width, ry, 0});
          r.line({x + lead_width + natural * q.format.width, ry, 0});
          d.stroke(c, p, r, place, true);
        };
        if (q.format.underline) rule(ys[k] - h / 5);
        if (q.format.strike) rule(ys[k] + h / 2);
        if (q.format.overline) rule(ys[k] + h + h / 5);
      }
      x += run_width;
      a = b;
    }
  }
  (void)complex;
}

void draw_mtext(Drawer& d, const Entity& e, const Context& c, const Pen& pen) {
  const V3 extrusion{e.num(210, 0), e.num(220, 0), e.num(230, 1)};
  if (std::fabs(extrusion.x) > 1e-9 || std::fabs(extrusion.y) > 1e-9) {
    d.count("MTEXT in a plane not parallel to the drawing's");
    return;
  }
  MText m;
  // Its content: the chunks (3) in order, then the last (1).
  for (size_t i = 0; i < e.count; ++i)
    if (e.tags[i].code == 3) m.content += e.tags[i].value;
  m.content += e.text(1);
  m.height = e.num(40, 1.0);
  m.width = e.num(41, 0);
  m.attachment = (int)e.integer(71, 1);
  m.spacing = e.num(44, 1.0);
  if (!(m.spacing > 0)) m.spacing = 1;
  m.style = e.text(7);
  m.insert = {e.num(10, 0), e.num(20, 0), e.num(30, 0)};
  // Its direction: the x axis it gives (11, in the WCS), else its rotation (50, degrees as ezdxf reads it).
  if (e.has(11)) {
    m.direction = {e.num(11, 1), e.num(21, 0), e.num(31, 0)};
    if (length(m.direction) < 1e-12) m.direction = {1, 0, 0};
  } else {
    const double r = e.num(50, 0) * PI / 180;
    m.direction = {std::cos(r), std::sin(r), 0};
  }
  if (e.integer(75, 0) != 0 && e.integer(76, 1) > 1) d.count("MTEXT columns (laid out as one column)");
  const Mat frame = c.place;
  if (extrusion.z < 0) m.ysign = -1;
  // A background in a colour of its own (not the canvas's), behind its column.
  const long fill = e.integer(90, 0);
  if ((fill & 1) && (fill & 3) != 3) {
    Pen bg = pen;
    bg.pattern.clear();
    if (e.has(421)) bg.color = (int)(e.integer(421, 0) & 0xFFFFFF);
    else if (e.has(63)) bg.color = aci_rgb((int)e.integer(63, 7));
    d.count("MTEXT background fill (not drawn: a fill would cover what lies under it)");
    (void)bg;
  }
  layout_mtext(d, c, pen, m, frame);
}

}  // namespace vc::dxf
