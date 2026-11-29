// dxf_pens.cpp: what an entity draws with (dxf.hpp). Its layer (an entity of a block on layer 0 takes its insert's),
// its colour (a true colour; an ACI by ezdxf's palette, the one the viewer's pane resolved it by; BYLAYER its layer's;
// BYBLOCK its insert's; ACI 7, the pen that contrasts with the paper, the default pen), its linetype's dashes (the
// pattern ezdxf compiles, scaled by the entity's and the drawing's linetype scale, no dash under 0.1), and whether it
// shows (its layer neither off nor frozen, the entity not invisible). A drawing's units by $INSUNITS.
#include <cctype>
#include <cmath>
#include <cstdlib>

#include "dxf.hpp"

namespace vc::dxf {

namespace {

// ezdxf's ACI palette (ezdxf.colors.DXF_DEFAULT_COLORS), index 0 to 255, three bytes each.
const char PALETTE[] =
    "000000ff0000ffff0000ff0000ffff0000ffff00ffffffff808080c0c0c0ff0000ff7f7fa50000a552527f00007f3f3f"
    "4c00004c2626260000261313ff3f00ff9f7fa52900a567527f1f007f4f3f4c13004c2f26260900261713ff7f00ffbf7f"
    "a55200a57c527f3f007f5f3f4c26004c3926261300261c13ffbf00ffdf7fa57c00a591527f5f007f6f3f4c39004c4226"
    "261c00262113ffff00ffff7fa5a500a5a5527f7f007f7f3f4c4c004c4c26262600262613bfff00dfff7f7ca50091a552"
    "5f7f006f7f3f394c00424c261c26002126137fff00bfff7f52a5007ca5523f7f005f7f3f264c00394c261326001c2613"
    "3fff009fff7f29a50067a5521f7f004f7f3f134c002f4c2609260017261300ff007fff7f00a50052a552007f003f7f3f"
    "004c00264c2600260013261300ff3f7fff9f00a52952a567007f1f3f7f4f004c13264c2f00260913581700ff7f7fffbf"
    "00a55252a57c007f3f3f7f5f004c26264c3900261313581c00ffbf7fffdf00a57c52a591007f5f3f7f6f004c39264c42"
    "00261c13585800ffff7fffff00a5a552a5a5007f7f3f7f7f004c4c264c4c00262613585800bfff7fdfff007ca55291a5"
    "005f7f3f6f7f00394c26427e001c26135858007fff7fbfff0052a5527ca5003f7f3f5f7f00264c26397e001326131c58"
    "003fff7f9fff0029a55267a5001f7f3f4f7f00134c262f7e0009261317580000ff7f7fff0000a55252a500007f3f3f7f"
    "00004c26267e0000261313583f00ff9f7fff2900a56752a51f007f4f3f7f13004c2f267e0900261713587f00ffbf7fff"
    "5200a57c52a53f007f5f3f7f26004c39267e1300261c1358bf00ffdf7fff7c00a59152a55f007f6f3f7f39004c42264c"
    "1c0026581358ff00ffff7fffa500a5a552a57f007f7f3f7f4c004c4c264c260026581358ff00bfff7fdfa5007ca55291"
    "7f005f7f3f6f4c00394c264226001c581358ff007fff7fbfa50052a5527c7f003f7f3f5f4c00264c263926001358131c"
    "ff003fff7f9fa50029a552677f001f7f3f4f4c00134c262f260009581317000000656565666666999999ccccccffffff";

std::string upper(std::string text) {
  for (char& ch : text) ch = (char)std::toupper((unsigned char)ch);
  return text;
}

std::string trim(const std::string& text) {
  size_t a = 0, b = text.size();
  while (a < b && std::isspace((unsigned char)text[a])) ++a;
  while (b > a && std::isspace((unsigned char)text[b - 1])) --b;
  return text.substr(a, b - a);
}

int hexdigit(char c) { return c <= '9' ? c - '0' : (c | 0x20) - 'a' + 10; }

}  // namespace

int aci_rgb(int aci) {
  if (aci == 7 || aci <= 0 || aci >= 256) return DEFAULT_PEN;
  int rgb = 0;
  for (int k = 0; k < 6; ++k) rgb = (rgb << 4) | hexdigit(PALETTE[6 * aci + k]);
  return rgb;
}

int raw_color(long raw, int by_block, int by_layer) {
  const unsigned long value = (unsigned long)raw & 0xFFFFFFFFul;
  switch ((value >> 24) & 0xFF) {
    case 0xC0: return by_layer;
    case 0xC1: return by_block;
    case 0xC2: return (int)(value & 0xFFFFFF);
    case 0xC3: return aci_rgb((int)(value & 0xFF));
    default: return by_block;
  }
}

std::vector<double> compile_linetype(const Entity& ltype, bool& complex) {
  // ezdxf's Linetype.simplified_line_pattern: elements merged by sign, a gap closing the total length, a leading
  // gap moved to the end; a complex linetype (text or shapes in it) a continuous line.
  complex = false;
  std::vector<double> elements;
  double total = 0;
  for (size_t i = 0; i < ltype.count; ++i) {
    const Tag& t = ltype.tags[i];
    if (t.code == 40) total = number(t.value, "LTYPE's code 40");
    if (t.code == 49) elements.push_back(number(t.value, "LTYPE's code 49"));
    if (t.code == 74 && std::atol(t.value.c_str()) != 0) complex = true;
  }
  if (complex || elements.size() < 2) return {};
  auto sign = [](double v) { return v < 0 ? -1 : v > 0 ? 1 : 0; };
  std::vector<double> merged;
  double buffer = elements[0];
  int previous = sign(buffer);
  for (size_t i = 1; i < elements.size(); ++i) {
    if (sign(elements[i]) == previous) {
      buffer += elements[i];
    } else {
      merged.push_back(buffer);
      buffer = elements[i];
      previous = sign(buffer);
    }
  }
  merged.push_back(buffer);
  if (merged.size() < 2 || total <= 0) return {};
  double sum = 0;
  for (double e : merged) sum += std::fabs(e);
  if (total > sum) merged.push_back(sum - total);
  if (merged[0] < 0) {
    double e = merged.front();
    merged.erase(merged.begin());
    if (merged.back() < 0) merged.back() += e; else merged.push_back(e);
  }
  for (double& e : merged) e = std::fabs(e);
  if (merged.size() < 2) return {};
  return merged;
}

void dash(const std::vector<std::array<double, 2>>& line, const std::vector<double>& pattern,
          std::vector<double>& segments) {
  // ezdxf's LineTypeRenderer: the pattern runs on along the line's vertices, dash, gap, dash..., from its start.
  const size_t n = pattern.size();
  size_t index = 0;
  double left = pattern[0];
  bool on = true;
  auto cycle = [&] {
    index = (index + 1) % n;
    left = pattern[index];
    on = !on;
  };
  for (size_t k = 1; k < line.size(); ++k) {
    const double ax = line[k - 1][0], ay = line[k - 1][1];
    const double dx = line[k][0] - ax, dy = line[k][1] - ay;
    const double length = std::hypot(dx, dy);
    if (!(length > 1e-12)) continue;
    const double ux = dx / length, uy = dy / length;
    double at = 0;
    while (length - at > left) {
      if (on) segments.insert(segments.end(), {ax + ux * at, ay + uy * at, ax + ux * (at + left), ay + uy * (at + left)});
      at += left;
      cycle();
    }
    const double rest = length - at;
    if (rest > 0) {
      if (on) segments.insert(segments.end(), {ax + ux * at, ay + uy * at, ax + dx, ay + dy});
      left -= rest;
      if (std::fabs(left) <= 1e-9 * std::max(1.0, pattern[index])) cycle();
    }
  }
}

Units units(int code) {
  // $INSUNITS: its name as ezdxf names it, and millimetres per unit (none for unitless, and for a code that names
  // no length the drawing could be measured in).
  static const struct { const char* name; double mm; } TABLE[] = {
      {"Unitless", 0}, {"Inches", 25.4}, {"Feet", 304.8}, {"Miles", 1609344.0}, {"Millimeters", 1.0},
      {"Centimeters", 10.0}, {"Meters", 1000.0}, {"Kilometers", 1e6}, {"Microinches", 25.4e-6}, {"Mils", 0.0254},
      {"Yards", 914.4}, {"Angstroms", 1e-7}, {"Nanometers", 1e-6}, {"Microns", 1e-3}, {"Decimeters", 100.0},
      {"Decameters", 1e4}, {"Hectometers", 1e5}, {"Gigameters", 1e12}, {"AstronomicalUnits", 1.495978707e14},
      {"Lightyears", 9.4607304725808e18}, {"Parsecs", 3.0856775814913673e19},
      {"USSurveyFeet", 1200000.0 / 3937.0}, {"USSurveyInch", 100000.0 / 3937.0},
      {"USSurveyYard", 3600000.0 / 3937.0}, {"USSurveyMile", 6336000000.0 / 3937.0}};
  Units u;
  u.code = code;
  if (code >= 0 && code < (int)(sizeof TABLE / sizeof TABLE[0])) {
    u.name = TABLE[code].name;
    if (TABLE[code].mm > 0) u.mm = TABLE[code].mm;
  }
  return u;
}

int Drawer::layer_color(const std::string& layer) const {
  auto found = file.layers.find(upper(layer));
  if (found == file.layers.end()) return DEFAULT_PEN;  // an undefined layer: the default pen, as a CAD program makes it
  if (found->second.rgb) return (int)*found->second.rgb;
  return aci_rgb(found->second.aci);
}

Pen Drawer::pen(const Entity& e, const Context& c) const {
  Pen pen;
  std::string layer = trim(e.text(8, "0"));
  if (layer.empty() || layer == "0") layer = c.layer;
  pen.layer = layer;
  auto found = file.layers.find(upper(layer));
  if (found != file.layers.end() && (found->second.off || found->second.frozen)) pen.visible = false;
  if (e.integer(60, 0) == 1) pen.visible = false;
  if (e.has(420)) {
    pen.color = (int)(e.integer(420, 0) & 0xFFFFFF);
  } else {
    long aci = e.integer(62, 256);
    if (aci == 0) pen.color = c.color;
    else if (aci == 256) pen.color = layer_color(layer);
    else pen.color = aci_rgb((int)std::labs(aci));
  }
  std::string ltype = upper(trim(e.text(6, "BYLAYER")));
  if (ltype == "BYLAYER") ltype = found != file.layers.end() ? found->second.linetype : "CONTINUOUS";
  else if (ltype == "BYBLOCK") ltype = c.linetype;
  pen.linetype = ltype;
  auto pattern = file.linetypes.find(ltype);
  if (pattern != file.linetypes.end() && pattern->second.size() >= 2) {
    const double scale = e.num(48, 1.0) * file.header_number("$LTSCALE", 1.0);
    const double least = 0.1;  // ezdxf's minimum dash, in drawing units
    if (std::isfinite(scale) && scale > 0) {
      for (double element : pattern->second) pen.pattern.push_back(std::max(element * scale, least));
      if (pen.pattern.size() % 2) pen.pattern.pop_back();
    }
  }
  return pen;
}

}  // namespace vc::dxf
